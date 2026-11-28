"""Filter control panels for Dear PyGui.

Every panel talks to a *host* (the main window) through a small interface:

    host.on_param_change(index, name, value)   # name=None -> "filter changed, reprocess"
    host.on_enable_change(index, enabled)
    host.on_remove(index)
    host.on_move(index, delta)                 # reorder (-1 = up, +1 = down)
    host.toggle_picking(index)                 # color pick mode for transparency
    host.is_picking(index) -> bool
    host.auto_background(index)
    host.filter_count() -> int
"""

from __future__ import annotations
import dearpygui.dearpygui as dpg
from typing import Dict, Any, Optional

import numpy as np
from impresionrip.core.filters import (Filter, ColorTransparencyFilter, HalftoneFilter,
                          WhiteInkFilter, HalftonePattern, ScreeningAlgorithm, HalftoneLayer)
from impresionrip.core.filters.halftone import HALFTONE_PRESETS


# Sentinel param name: "the filter was modified directly, please reprocess"
FILTER_MODIFIED = None

# Negative width = fill the row but leave this many pixels for the label on the right
SLIDER_W = -150
HINT = (150, 150, 150)
ACCENT = (110, 190, 255)


def _color_to_unit(color) -> tuple:
    """DPG color widgets may report 0-255 or 0-1 values; normalize to 0-1."""
    vals = [float(c) for c in color[:3]]
    if any(v > 1.0 for v in vals):
        vals = [v / 255.0 for v in vals]
    return tuple(vals)


def _to_hex(color) -> str:
    return "#" + "".join(f"{int(round(max(0, min(1, c)) * 255)):02X}" for c in color[:3])


def tip(text: str, item=None) -> None:
    """Attach a hover tooltip to an item (default: the last added item)."""
    if not text:
        return
    with dpg.tooltip(item if item is not None else dpg.last_item()):
        dpg.add_text(text, wrap=320)


def bind(fn, *args):
    """DPG callback that calls fn(*args, value).

    DPG decides how many arguments to pass (sender, app_data, user_data) by counting
    the callback's parameters, so a lambda with a 3rd default-argument parameter used to
    capture a loop variable receives user_data (None) there instead. This wrapper always
    takes exactly (sender, app_data).
    """
    def callback(sender, app_data):
        return fn(*args, app_data)
    return callback


class FilterControlPanel:
    """Base class for filter control panels."""

    def __init__(self, filter_obj: Filter, index: int, host):
        self.filter = filter_obj
        self.index = index
        self.host = host
        self.widget_tags: Dict[str, str] = {}

    # ---- helpers -------------------------------------------------------------
    @property
    def prefix(self) -> str:
        return f"filter_{self.index}"

    def _set(self, name: str, value: Any) -> None:
        self.host.on_param_change(self.index, name, value)

    def _notify_modified(self) -> None:
        """Tell the host the filter changed outside of set_param."""
        self.host.on_param_change(self.index, FILTER_MODIFIED, None)

    def _desc(self, name: str) -> str:
        p = next((p for p in self.filter.PARAMETERS if p.name == name), None)
        return p.description if p else ""

    def _param_def(self, name: str):
        return next((p for p in self.filter.PARAMETERS if p.name == name), None)

    # ---- layout --------------------------------------------------------------
    def create_ui(self, parent) -> int:
        """Create the filter panel UI."""
        title = f"{self.index + 1}. {self.filter.DISPLAY_NAME}"
        if not self.filter.enabled:
            title += "  (off)"
        with dpg.collapsing_header(label=title, default_open=True,
                                   tag=f"{self.prefix}_header", parent=parent) as header:
            tip(self.filter.DESCRIPTION, header)
            with dpg.group(horizontal=True):
                dpg.add_checkbox(label="On", default_value=self.filter.enabled,
                                 callback=lambda s, a: self.host.on_enable_change(self.index, a),
                                 tag=f"{self.prefix}_on")
                tip("Turn this filter on/off without losing its settings")
                dpg.add_spacer(width=6)
                dpg.add_button(label=" Up ", small=True, enabled=self.index > 0,
                               callback=lambda: self.host.on_move(self.index, -1))
                tip("Move up (filters run top to bottom)")
                dpg.add_button(label="Down", small=True,
                               enabled=self.index < self.host.filter_count() - 1,
                               callback=lambda: self.host.on_move(self.index, +1))
                tip("Move down (filters run top to bottom)")
                dpg.add_button(label="Reset", small=True, callback=self._on_reset,
                               tag=f"{self.prefix}_reset")
                tip("Restore this filter's default settings")
                dpg.add_button(label="Remove", small=True, tag=f"{self.prefix}_remove",
                               callback=lambda: self.host.on_remove(self.index))
                tip("Delete this filter (Ctrl+Z brings it back)")
            dpg.add_group(tag=f"{self.prefix}_params")
            self._create_parameters(f"{self.prefix}_params")
            dpg.add_spacer(height=6)
        return header

    def _create_parameters(self, parent) -> None:
        """Create parameter widgets based on filter PARAMETERS."""
        for param in self.filter.PARAMETERS:
            if param.name == "enabled":
                continue  # duplicates the header's On checkbox
            self._param_widget(parent, param.name)

    def _param_widget(self, parent, name: str, label: Optional[str] = None,
                      choices_labels: Optional[Dict[str, str]] = None) -> None:
        """Generic widget for one declared parameter (with tooltip)."""
        param = self._param_def(name)
        if param is None:
            return
        # "_p_" namespace keeps setting names from clashing with panel tags (_on, _params...)
        tag = f"{self.prefix}_p_{param.name}"
        value = self.filter.get_param(param.name, param.default)
        label = label or param.label
        cb = bind(self._set, param.name)

        if param.param_type == "float":
            dpg.add_slider_float(label=label, default_value=float(value), width=SLIDER_W,
                                 min_value=param.min_value if param.min_value is not None else 0.0,
                                 max_value=param.max_value if param.max_value is not None else 1.0,
                                 format="%.2f", callback=cb, tag=tag, parent=parent)
        elif param.param_type == "int":
            dpg.add_slider_int(label=label, default_value=int(value), width=SLIDER_W,
                               min_value=int(param.min_value or 0),
                               max_value=int(param.max_value if param.max_value is not None else 100),
                               callback=cb, tag=tag, parent=parent)
        elif param.param_type == "bool":
            dpg.add_checkbox(label=label, default_value=bool(value), callback=cb, tag=tag, parent=parent)
        elif param.param_type == "choice":
            if choices_labels:
                back = {v: k for k, v in choices_labels.items()}
                dpg.add_combo(label=label, items=list(choices_labels.values()), width=SLIDER_W,
                              default_value=choices_labels.get(value, str(value)), tag=tag, parent=parent,
                              callback=bind(lambda n, a: self._set(n, back.get(a, a)), param.name))
            else:
                dpg.add_combo(label=label, default_value=str(value), items=param.choices or [],
                              width=SLIDER_W, callback=cb, tag=tag, parent=parent)
        elif param.param_type == "color":
            dpg.add_color_edit(label=label, default_value=value, callback=cb, tag=tag,
                               parent=parent, alpha_bar=True)
        elif param.param_type == "curve":
            dpg.add_text(f"{label}: curve editor not available yet", parent=parent, color=HINT)
            return
        else:
            return  # json / internal parameters are not shown

        desc = param.description
        if param.param_type in ("float", "int"):
            desc = (desc + "\n" if desc else "") + "Ctrl+click to type an exact value."
        tip(desc)
        self.widget_tags[param.name] = tag

    def _section(self, parent, text: str) -> None:
        dpg.add_spacer(height=4, parent=parent)
        dpg.add_text(text, color=ACCENT, parent=parent)

    # ---- actions -------------------------------------------------------------
    def _on_reset(self, sender=None, app_data=None) -> None:
        # Re-run __init__ so filters that keep extra state (targets, layers) reset too
        enabled = self.filter.enabled
        self.filter.__init__()
        self.filter.enabled = enabled
        self._rebuild()
        self._notify_modified()

    def _rebuild(self) -> None:
        """Recreate the parameter widgets from the filter's current values."""
        params_tag = f"{self.prefix}_params"
        if dpg.does_item_exist(params_tag):
            dpg.delete_item(params_tag, children_only=True)
            self.widget_tags.clear()
            self._create_parameters(params_tag)

    def update_filter(self, filter_obj: Filter) -> None:
        self.filter = filter_obj
        self._rebuild()


class ColorTransparencyPanel(FilterControlPanel):
    """Specialized panel for Color Transparency filter."""

    PREVIEW_LABELS = {"result": "Result", "mask": "Mask (white = kept)", "original": "Original"}

    def _create_parameters(self, parent) -> None:
        picking = self.host.is_picking(self.index)

        # Quick actions
        with dpg.group(horizontal=True, parent=parent):
            dpg.add_button(label="Stop picking" if picking else "Pick color from image",
                           tag=f"{self.prefix}_pick", callback=lambda: self.host.toggle_picking(self.index))
            tip("Then click colors on either image view to remove them.\n"
                "Each click adds a color; click a removed area again to extend it.\n"
                "Right-click or Esc to stop.")
            dpg.add_button(label="Auto background", callback=lambda: self.host.auto_background(self.index))
            tip("Detects the background color from the image border and removes it\n"
                "(contiguous, so the same color inside the design is kept).")
        with dpg.group(horizontal=True, parent=parent):
            dpg.add_button(label="Remove white", small=True,
                           callback=lambda: self._quick_add((1.0, 1.0, 1.0)))
            dpg.add_button(label="Remove black", small=True,
                           callback=lambda: self._quick_add((0.0, 0.0, 0.0)))
            dpg.add_button(label="+ Custom color", small=True,
                           callback=lambda: self._quick_add((0.0, 1.0, 0.0)))
            tip("Adds a color you can set with the swatch below")
        if picking:
            dpg.add_text("Picking: click a color in the Original or Processed view",
                         color=(255, 200, 100), parent=parent)

        # Color list
        targets = self.filter.get_targets()
        with dpg.group(horizontal=True, parent=parent):
            dpg.add_text(f"Colors to remove ({len(targets)})", color=ACCENT)
            if targets:
                dpg.add_button(label="Clear all", small=True, callback=self._clear_targets)
        dpg.add_group(tag=f"{self.prefix}_targets", parent=parent)
        self._render_color_targets()

        # Options
        self._section(parent, "Edge (hard cut)")
        self._param_widget(parent, "cut_edge", label="Cut edge (px)")
        dpg.add_text("+ cuts deeper into the design, - keeps more around it",
                     color=HINT, parent=parent)
        self._param_widget(parent, "defringe", label="Clean edge color (no halo)")
        self._param_widget(parent, "edge_clean_strength", label="Edge clean %")
        self._param_widget(parent, "edge_clean_width", label="Edge width (px)")
        self._param_widget(parent, "despeckle", label="Remove specks (px)")
        self._param_widget(parent, "fill_holes", label="Fill holes (px)")
        self._param_widget(parent, "contiguous", label="Contiguous (keep same color inside design)")
        self._param_widget(parent, "invert_mask", label="Invert (keep only these colors)")
        self._param_widget(parent, "preview_mode", label="Preview", choices_labels=self.PREVIEW_LABELS)

    def _render_color_targets(self) -> None:
        container = f"{self.prefix}_targets"
        if not dpg.does_item_exist(container):
            return
        dpg.delete_item(container, children_only=True)

        targets = self.filter.get_targets()
        if not targets:
            dpg.add_text("No colors yet - use 'Pick color from image' or a quick button.",
                         parent=container, color=HINT, wrap=420)
            return
        for i, t in enumerate(targets):
            with dpg.group(parent=container):
                with dpg.group(horizontal=True):
                    r, g, b = [int(round(c * 255)) for c in t.color]
                    dpg.add_color_edit(default_value=(r, g, b, 255), no_alpha=True, no_inputs=True,
                                       no_label=True, width=36,
                                       callback=bind(lambda idx, a: self._update_target(
                                           idx, "color", _color_to_unit(a), refresh=True), i))
                    tip("Click to change the color")
                    dpg.add_checkbox(label=_to_hex(t.color), default_value=t.enabled,
                                     callback=bind(self._update_target, i, "enabled"))
                    tip("Enable/disable this color")
                    if t.seeds:
                        dpg.add_text(f"{len(t.seeds)} pick{'s' if len(t.seeds) > 1 else ''}", color=HINT)
                        tip("Places you clicked; used by Contiguous mode")
                    dpg.add_button(label="X", small=True,
                                   callback=bind(lambda idx, a: self._remove_target(idx), i))
                    tip("Stop removing this color")
                dpg.add_slider_float(label=f"Tolerance##{self.prefix}_{i}", default_value=t.tolerance,
                                     min_value=0.0, max_value=1.0, format="%.2f", width=SLIDER_W,
                                     callback=bind(self._update_target, i, "tolerance"))
                tip("How different a color may be and still be removed.\n"
                    "Raise it if specks, noise or a light edge of the color remain.\n"
                    "The cut stays hard: pixels are kept or fully transparent.\nCtrl+click to type.")
                dpg.add_separator()

    def refresh(self) -> None:
        """Rebuild the whole panel body (e.g. after picking state or targets change)."""
        self._rebuild()

    def add_color(self, color, seed=None, tolerance: float = 0.12, feather: float = 0.0) -> None:
        """Add a color to remove; a seed near an existing similar color extends it instead."""
        from impresionrip.core.filters.color_transparency import rgb_to_lab
        import numpy as np
        lab = rgb_to_lab(np.array(color[:3], dtype=np.float32))
        for i, t in enumerate(self.filter.get_targets()):
            d = float(np.linalg.norm(rgb_to_lab(np.array(t.color, dtype=np.float32)) - lab))
            if d <= max(t.tolerance * 100.0, 3.0):
                if seed is not None:
                    self.filter.update_target(i, seeds=list(t.seeds) + [tuple(seed)])
                self.refresh()
                self._notify_modified()
                return i
        self.filter.add_target(tuple(color[:3]), tolerance, feather, seed=seed)
        self.refresh()
        self._notify_modified()
        return len(self.filter.get_targets()) - 1

    def _quick_add(self, color) -> None:
        self.filter.add_target(tuple(color), 0.12, 0.0)
        self.refresh()
        self._notify_modified()

    def _clear_targets(self) -> None:
        self.filter.clear_targets()
        self.refresh()
        self._notify_modified()

    def _remove_target(self, index: int) -> None:
        self.filter.remove_target(index)
        self.refresh()
        self._notify_modified()

    def _update_target(self, index: int, attr: str, value: Any, refresh: bool = False) -> None:
        self.filter.update_target(index, **{attr: value})
        if refresh:
            self.refresh()
        self._notify_modified()


class HalftonePanel(FilterControlPanel):
    """Specialized panel for Halftone filter."""

    SOURCE_LABELS = {
        "darkness": "Darkness (dark = big dots)",
        "lightness": "Lightness (light = big dots)",
        "opacity": "Opacity (screens soft/semi-transparent areas)",
        "C": "Cyan separation", "M": "Magenta separation",
        "Y": "Yellow separation", "K": "Black (K) separation",
    }
    PATTERN_LABELS = {
        "round_dots": "Round dots", "square_dots": "Square dots", "diamond_dots": "Diamond dots",
        "lines_h": "Lines horizontal", "lines_v": "Lines vertical",
        "lines_d45": "Lines 45 deg", "lines_d135": "Lines 135 deg",
        "cross_hatch": "Cross hatch", "bayer": "Bayer dither", "fm_stochastic": "Stochastic (FM)",
    }
    ALGO_LABELS = {"am": "AM - dot size varies (classic)", "fm": "FM - dot count varies",
                   "hybrid": "Hybrid - AM with slight randomness",
                   "error_diffusion": "Error diffusion (uses FM)"}
    RAMP_W, RAMP_H = 400, 48

    def _create_parameters(self, parent) -> None:
        with dpg.group(horizontal=True, parent=parent):
            dpg.add_text("Dots are solid, gaps are fully transparent.", color=HINT)
            dpg.add_button(label="View at 100%", small=True,
                           callback=lambda: getattr(self.host, "_zoom_1_to_1", lambda: None)())
            tip("Zoom the image views to 1:1 to see the real dots\n"
                "(the fitted preview is scaled down and blurs them).")
        self._param_widget(parent, "dpi")
        self._param_widget(parent, "global_angle", label="Extra angle (all screens)")
        self._param_widget(parent, "invert", label="Swap dots and gaps")

        self._section(parent, "Screens")
        with dpg.group(horizontal=True, parent=parent):
            dpg.add_button(label="+ Add Screen", callback=self._add_layer, small=True)
            tip("Add another screen; screens combine (ink where any screen has a dot)")
            dpg.add_button(label="CMYK Preset", callback=self._add_cmyk_preset, small=True)
            tip("Four screens on the C/M/Y/K separations at 15/75/0/45 degrees")
        dpg.add_group(tag=f"{self.prefix}_layers", parent=parent)
        self._render_layers()

    # ---- screen list -----------------------------------------------------------
    def _render_layers(self) -> None:
        container = f"{self.prefix}_layers"
        if not dpg.does_item_exist(container):
            return
        dpg.delete_item(container, children_only=True)
        layers = self.filter.get_layers()
        if not layers:
            dpg.add_text("No screens - add one or use the CMYK preset.", color=HINT, parent=container)
        for i, layer in enumerate(layers):
            label = (f"Screen {i+1}: {self.PATTERN_LABELS.get(layer.pattern.value, layer.pattern.value)}"
                     f" from {layer.channel}")
            with dpg.tree_node(label=label, default_open=len(layers) <= 2, parent=container) as node:
                self._create_layer_controls(i, layer, node)

    def _dpi(self) -> float:
        return float(self.filter.get_param("dpi", 300))

    def _combo(self, parent, label, labels: Dict[str, str], value, on_change, help_text=""):
        back = {v: k for k, v in labels.items()}
        dpg.add_combo(label=label, items=list(labels.values()), width=SLIDER_W,
                      default_value=labels.get(value, value), parent=parent,
                      callback=lambda s, a: on_change(back.get(a, a)))
        tip(help_text)

    def _slider(self, parent, idx, attr, label, lo, hi, fmt, help_text, value=None, to_model=None):
        cur = getattr(self.filter.get_layers()[idx], attr) if value is None else value
        conv = to_model or (lambda v: v)
        dpg.add_slider_float(label=f"{label}##{self.prefix}_{idx}_{attr}", default_value=float(cur),
                             min_value=lo, max_value=hi, format=fmt, width=SLIDER_W, parent=parent,
                             callback=lambda s, a: self._update_layer(idx, attr, conv(a)))
        tip(help_text + "\nCtrl+click to type an exact value.")

    def _create_layer_controls(self, idx: int, layer: HalftoneLayer, parent) -> None:
        dpi = self._dpi()

        # Live ramp: 0% -> 100% tone with this screen's settings, at real pixel size
        tex = f"{self.prefix}_{idx}_ramp_tex"
        with dpg.texture_registry():
            if dpg.does_item_exist(tex):
                dpg.delete_item(tex)
            dpg.add_raw_texture(self.RAMP_W, self.RAMP_H, self._ramp_pixels(layer),
                                format=dpg.mvFormat_Float_rgba, tag=tex)
        dpg.add_text("Tone 0% -> 100% (actual pixel size):", color=HINT, parent=parent)
        dpg.add_image(tex, parent=parent)
        tip("How this screen turns tones into dots. Black = dot, white = empty (transparent).")

        with dpg.group(horizontal=True, parent=parent):
            dpg.add_text("Preset:")
            for name in HALFTONE_PRESETS:
                dpg.add_button(label=name.split(" ")[0], small=True,
                               callback=lambda s, a, u: self._apply_preset(u[0], u[1]),
                               user_data=(idx, name))
                tip(f"{name}: dot spacing {HALFTONE_PRESETS[name]['spacing']:.0f} px")

        self._section(parent, "Dots")
        self._slider(parent, idx, "frequency", "Dot spacing (px)", 2.0, 60.0, "%.1f px",
                     f"Distance between dot centers = the biggest a dot can get.\n"
                     f"Bigger = coarser, more visible dots. "
                     f"Currently {layer.frequency:.0f} LPI at {dpi:.0f} DPI.",
                     value=layer.spacing_px(dpi), to_model=lambda px: dpi / max(px, 0.5))
        self._slider(parent, idx, "dot_scale", "Dot size %", 25.0, 200.0, "%.0f %%",
                     "Makes every dot bigger (>100) or smaller (<100) for the same tone.")
        self._slider(parent, idx, "min_dot", "Smallest dot %", 0.0, 50.0, "%.1f %%",
                     "Dots smaller than this (as % of a cell) are dropped.\n"
                     "Raise it if tiny dots don't print or wash out.")
        self._slider(parent, idx, "max_dot", "Largest dot %", 10.0, 100.0, "%.0f %%",
                     "Dots never grow past this, so gaps stay open in dark areas\n"
                     "(unless 'Solid above' makes them solid).")
        self._slider(parent, idx, "solid_above", "Solid above %", 50.0, 100.0, "%.0f %%",
                     "Tones at or above this print solid (no pinholes). 100 = never solid.")
        self._combo(parent, "Shape", self.PATTERN_LABELS, layer.pattern.value,
                    lambda v: self._update_layer(idx, "pattern", v, rebuild=True))
        if layer.pattern.value in ("round_dots", "square_dots", "diamond_dots"):
            self._slider(parent, idx, "stretch", "Stretch (oval)", 1.0, 4.0, "%.2f x",
                         "1 = round/regular. Higher = elongated dots along the angle.")
        self._slider(parent, idx, "angle", "Angle", 0.0, 180.0, "%.0f deg",
                     "Rotation of the dot grid. 45 deg is least visible for single screens.")
        self._slider(parent, idx, "offset_x", "Shift X", -30.0, 30.0, "%.1f px",
                     "Moves the dot grid horizontally (e.g. to center dots on a detail).")
        self._slider(parent, idx, "offset_y", "Shift Y", -30.0, 30.0, "%.1f px",
                     "Moves the dot grid vertically.")

        self._section(parent, "Tone")
        self._combo(parent, "Dot size from", self.SOURCE_LABELS, layer.channel,
                    lambda v: self._update_layer(idx, "channel", v, rebuild=True),
                    "What decides how big the dots are. Fully transparent pixels never get dots.")
        self._slider(parent, idx, "contrast", "Contrast", -1.0, 1.0, "%.2f",
                     "+ = more difference between small and big dots, - = flatter.")
        self._slider(parent, idx, "midtones", "Midtones", -1.0, 1.0, "%.2f",
                     "+ = bigger dots in mid tones, - = smaller.")
        dpg.add_checkbox(label=f"Invert tone##{self.prefix}_{idx}", default_value=layer.invert_tone,
                         parent=parent, callback=lambda s, a: self._update_layer(idx, "invert_tone", a))
        tip("Big dots where they would be small, and the other way around.")

        self._section(parent, "Screen type")
        self._combo(parent, "Algorithm", self.ALGO_LABELS, layer.algorithm.value,
                    lambda v: self._update_layer(idx, "algorithm", v, rebuild=True))
        if layer.algorithm.value != "am" or layer.pattern.value in ("bayer", "fm_stochastic"):
            self._slider(parent, idx, "size", "Grain (px)", 1.0, 20.0, "%.1f px",
                         "Dot cluster size for FM / Stochastic and Bayer.")
        with dpg.group(horizontal=True, parent=parent):
            dpg.add_checkbox(label=f"Enabled##{self.prefix}_{idx}_en", default_value=layer.enabled,
                             callback=lambda s, a: self._update_layer(idx, "enabled", a))
            dpg.add_button(label="Remove Screen", small=True, callback=lambda: self._remove_layer(idx))

    # ---- live ramp ---------------------------------------------------------------
    def _ramp_pixels(self, layer: HalftoneLayer) -> np.ndarray:
        """Black dots on white for a 0->100% tone ramp, flattened RGBA float."""
        w, h = self.RAMP_W, self.RAMP_H
        t = np.repeat(np.linspace(0.0, 1.0, w, dtype=np.float32)[None, :], h, axis=0)
        if layer.channel == "opacity":
            t = np.ones_like(t) * np.linspace(0.0, 1.0, w, dtype=np.float32)[None, :]
        cov = self.filter.apply_dot_limits(self.filter.tone_adjust(t, layer), layer)
        ink = cov > self.filter._threshold_map(layer, h, w)
        if self.filter.get_param("invert", False):
            ink = ~ink
        img = np.ones((h, w, 4), np.float32)
        img[ink, :3] = 0.0
        return img.ravel()

    def _refresh_ramp(self, idx: int) -> None:
        tex = f"{self.prefix}_{idx}_ramp_tex"
        layers = self.filter.get_layers()
        if dpg.does_item_exist(tex) and 0 <= idx < len(layers):
            dpg.set_value(tex, self._ramp_pixels(layers[idx]))

    # ---- actions -----------------------------------------------------------------
    def _apply_preset(self, idx: int, name: str) -> None:
        layers = self.filter.get_layers()
        if not 0 <= idx < len(layers):
            return
        pr = HALFTONE_PRESETS[name]
        layer = layers[idx]
        layer.frequency = self._dpi() / pr["spacing"]
        for k in ("min_dot", "max_dot", "solid_above", "dot_scale"):
            setattr(layer, k, pr[k])
        self.filter._update_layers_json()
        self._render_layers()
        self._notify_modified()

    def _add_layer(self, sender=None, app_data=None) -> None:
        self.filter.add_layer(HalftoneLayer())
        self._render_layers()
        self._notify_modified()

    def _add_cmyk_preset(self, sender=None, app_data=None) -> None:
        self.filter._layers.clear()
        for channel, angle in [("K", 45), ("C", 15), ("M", 75), ("Y", 0)]:
            self.filter.add_layer(HalftoneLayer(pattern=HalftonePattern.ROUND_DOTS,
                                                algorithm=ScreeningAlgorithm.AM,
                                                angle=angle, frequency=45, channel=channel))
        self._render_layers()
        self._notify_modified()

    def _remove_layer(self, index: int) -> None:
        self.filter.remove_layer(index)
        self._render_layers()
        self._notify_modified()

    def _update_layer(self, index: int, attr: str, value: Any, rebuild: bool = False) -> None:
        layers = self.filter.get_layers()
        if not 0 <= index < len(layers):
            return
        if attr == "pattern":
            value = HalftonePattern(value)
        elif attr == "algorithm":
            value = ScreeningAlgorithm(value)
        setattr(layers[index], attr, value)
        self.filter._update_layers_json()
        if rebuild:
            self._render_layers()  # combos change which controls are shown
        else:
            self._refresh_ramp(index)  # sliders: just redraw the ramp (keeps the drag alive)
        self._notify_modified()

    def _rebuild(self) -> None:
        super()._rebuild()  # e.g. DPI changed: spacing labels and ramps follow


class WhiteInkPanel(FilterControlPanel):
    """Specialized panel for White Ink filter."""

    PREVIEW_LABELS = {"composite": "Composite", "white_only": "White only",
                      "channels": "Channels (R=W1 G=W2)", "fabric_sim": "On fabric"}

    def _channel_controls(self, ch: str, parent) -> None:
        self._param_widget(parent, f"{ch}_enabled", label=f"Enabled##{ch}")
        self._param_widget(parent, f"{ch}_mode", label=f"Mode##{ch}")
        tip("invaginate = shrink white inside the edge (choke)\n"
            "extend = grow white past the edge (spread)")
        self._param_widget(parent, f"{ch}_choke_mm", label=f"Choke (mm)##{ch}")
        self._param_widget(parent, f"{ch}_spread_mm", label=f"Spread (mm)##{ch}")

    def _create_parameters(self, parent) -> None:
        self._param_widget(parent, "preview_mode", label="Preview", choices_labels=self.PREVIEW_LABELS)
        with dpg.tree_node(label="White channel 1 (W1)", default_open=True, parent=parent) as n1:
            self._channel_controls("w1", n1)
        with dpg.tree_node(label="White channel 2 (W2)", default_open=True, parent=parent) as n2:
            self._channel_controls("w2", n2)
        self._param_widget(parent, "min_threshold", label="Min white threshold")

        fr = self.filter.get_param("fabric_color_r", 0.1)
        fg = self.filter.get_param("fabric_color_g", 0.1)
        fb = self.filter.get_param("fabric_color_b", 0.1)
        dpg.add_color_edit(label="Fabric color", no_alpha=True, parent=parent,
                           default_value=(int(fr * 255), int(fg * 255), int(fb * 255), 255),
                           callback=self._on_fabric_color)
        tip("Garment color used by the 'On fabric' preview")
        # Any other declared params not covered above (e.g. dpi)
        # ("enabled" duplicates the header's On checkbox; the density curve has no editor yet)
        shown = {"preview_mode", "min_threshold", "fabric_color_r", "fabric_color_g", "fabric_color_b",
                 "enabled", "density_curve"}
        shown |= {f"{c}_{n}" for c in ("w1", "w2") for n in ("enabled", "mode", "choke_mm", "spread_mm")}
        for p in self.filter.PARAMETERS:
            if p.name not in shown:
                self._param_widget(parent, p.name)

    def _on_fabric_color(self, sender, app_data) -> None:
        r, g, b = _color_to_unit(app_data)
        self.filter.set_param("fabric_color_r", r)
        self.filter.set_param("fabric_color_g", g)
        self.filter.set_param("fabric_color_b", b)
        self._notify_modified()


class EditPanel(FilterControlPanel):
    """Edit (select & paint) filter: the tools live in the new Qt interface; here we only
    show what's recorded so projects made there still work in the classic UI."""

    def _create_parameters(self, parent) -> None:
        n = len(self.filter.get_ops())
        dpg.add_text(f"{n} recorded edit{'s' if n != 1 else ''} (lasso, brush, fill...)", parent=parent)
        dpg.add_text("Selection and paint tools are in the new interface (start_qt.bat).",
                     parent=parent, color=HINT, wrap=420)
        if n:
            dpg.add_button(label="Clear edits", small=True, parent=parent, callback=self._clear)

    def _clear(self, sender=None, app_data=None) -> None:
        self.filter.clear_ops()
        self._rebuild()
        self._notify_modified()


def create_filter_panel(filter_obj: Filter, index: int, host) -> FilterControlPanel:
    """Factory to create appropriate panel for filter type."""
    from impresionrip.core.filters import EditFilter
    if isinstance(filter_obj, EditFilter):
        return EditPanel(filter_obj, index, host)
    if isinstance(filter_obj, ColorTransparencyFilter):
        cls = ColorTransparencyPanel
    elif isinstance(filter_obj, HalftoneFilter):
        cls = HalftonePanel
    elif isinstance(filter_obj, WhiteInkFilter):
        cls = WhiteInkPanel
    else:
        cls = FilterControlPanel
    return cls(filter_obj, index, host)
