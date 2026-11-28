"""Filter cards for the Filters dock.

Each card edits one filter of the model's chain and reports back to a *host* (the main
window) through this interface:

    host.on_param_change(index, name, value)   # name=None -> filter changed directly
    host.on_enable_change(index, enabled)
    host.on_remove(index)
    host.on_move(index, delta)
    host.toggle_picking(index) / host.is_picking(index)
    host.auto_background(index)
    host.filter_count()
    host.view_actual_size()
"""

from __future__ import annotations
from typing import Any, Dict, Optional, Tuple
import numpy as np
from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QPixmap
from PySide6.QtWidgets import QWidget, QLabel, QFrame, QVBoxLayout, QHBoxLayout, QCheckBox

from impresionrip.core.filters import (Filter, ColorTransparencyFilter, HalftoneFilter, WhiteInkFilter)
from impresionrip.core.filters.halftone import (HalftoneLayer, HalftonePattern, ScreeningAlgorithm,
                                                 HALFTONE_PRESETS)
from impresionrip.core.filters.color_transparency import rgb_to_lab
from impresionrip.core.output import OutputSettings
from impresionrip.qt_ui.convert import mask_to_qimage
from impresionrip.qt_ui.widgets import (Card, SliderRow, ColorButton, combo, labeled, toggle, section,
                                        muted, small_button, icon_button, hrow)

INT_DECIMALS = 0


def _hex(color) -> str:
    return "#" + "".join(f"{int(round(max(0.0, min(1.0, c)) * 255)):02X}" for c in color[:3])


class FilterCard(Card):
    """Base card: header controls + auto-generated parameter widgets."""

    HIDDEN = {"enabled"}  # duplicates the header's On switch

    def __init__(self, filt: Filter, index: int, host, collapsed: bool = False):
        super().__init__(f"{index + 1}.  {filt.DISPLAY_NAME}", collapsed=collapsed)
        self.filter = filt
        self.index = index
        self.host = host
        self.title.setToolTip(filt.DESCRIPTION)

        self.on = QCheckBox()
        self.on.setChecked(filt.enabled)
        self.on.setToolTip("Turn this filter on/off without losing its settings")
        self.on.toggled.connect(lambda v: self.host.on_enable_change(self.index, bool(v)))
        self.add_header_widget(self.on)
        up = icon_button("up", "Move up (filters run top to bottom)", lambda: self.host.on_move(self.index, -1))
        up.setEnabled(index > 0)
        down = icon_button("down", "Move down", lambda: self.host.on_move(self.index, +1))
        down.setEnabled(index < host.filter_count() - 1)
        for w in (up, down,
                  icon_button("reset", "Reset to default settings", self._reset),
                  icon_button("trash", "Remove filter (Ctrl+Z brings it back)",
                              lambda: self.host.on_remove(self.index))):
            self.add_header_widget(w)
        self.setProperty("disabledCard", not filt.enabled)
        self.build()

    # ---------------------------------------------------------------- building
    def build(self) -> None:
        self.clear_body()
        self.build_body(self.body_layout)

    def rebuild_later(self) -> None:
        """Rebuild after the current signal returns (never delete a widget inside its own slot)."""
        QTimer.singleShot(0, self.build)

    def build_body(self, lay: QVBoxLayout) -> None:
        shown = 0
        for p in self.filter.PARAMETERS:
            if p.name in self.HIDDEN:
                continue
            w = self.param_widget(p.name)
            if w is not None:
                lay.addWidget(w)
                shown += 1
        if not shown:
            lay.addWidget(muted("No adjustable settings in this version."))

    # ---------------------------------------------------------------- helpers
    def _param(self, name: str):
        return next((p for p in self.filter.PARAMETERS if p.name == name), None)

    def _set(self, name: str, value: Any) -> None:
        self.host.on_param_change(self.index, name, value)

    def modified(self) -> None:
        self.host.on_param_change(self.index, None, None)

    def param_widget(self, name: str, label: Optional[str] = None,
                     labels: Optional[Dict[str, str]] = None, suffix: str = "") -> Optional[QWidget]:
        p = self._param(name)
        if p is None:
            return None
        value = self.filter.get_param(p.name, p.default)
        label = label or p.label
        tip = p.description
        if p.param_type in ("float", "int"):
            lo = p.min_value if p.min_value is not None else 0.0
            hi = p.max_value if p.max_value is not None else (100.0 if p.param_type == "int" else 1.0)
            dec = INT_DECIMALS if p.param_type == "int" else (1 if hi - lo > 20 else 2)
            row = SliderRow(label, lo, hi, value, decimals=dec, suffix=suffix, tooltip=tip)
            cast = int if p.param_type == "int" else float
            row.valueChanged.connect(lambda v, n=p.name, c=cast: self._set(n, c(round(v)) if c is int else v))
            return row
        if p.param_type == "bool":
            return toggle(label, bool(value), lambda v, n=p.name: self._set(n, v), tip)
        if p.param_type == "choice":
            items = [(c, (labels or {}).get(c, c.replace("_", " ").capitalize())) for c in (p.choices or [])]
            return labeled(label, combo(items, value, lambda v, n=p.name: self._set(n, v)), tip)
        if p.param_type == "color":
            b = ColorButton(tuple(value)[:3])
            b.colorChanged.connect(lambda c, n=p.name: self._set(n, c))
            return labeled(label, b, tip)
        return None  # json / curve: not editable here

    def _reset(self) -> None:
        enabled = self.filter.enabled
        self.filter.__init__()
        self.filter.enabled = enabled
        self.rebuild_later()
        self.modified()


# ====================================================================== transparency
class TransparencyCard(FilterCard):
    def build_body(self, lay: QVBoxLayout) -> None:
        picking = self.host.is_picking(self.index)
        pick = small_button("Stop picking" if picking else "Pick color from image",
                            lambda: self.host.toggle_picking(self.index), checkable=True,
                            tooltip="Click colors on the image to remove them. Each click adds a "
                                    "color; clicking a removed area again extends it.\n"
                                    "Right-click or Esc to stop.")
        pick.setChecked(picking)
        lay.addWidget(hrow(pick, small_button("Auto background", lambda: self.host.auto_background(self.index),
                                              tooltip="Detects the background color from the image border "
                                                      "and removes it (contiguous).")))
        lay.addWidget(hrow(small_button("Remove white", lambda: self._quick((1.0, 1.0, 1.0))),
                           small_button("Remove black", lambda: self._quick((0.0, 0.0, 0.0))),
                           small_button("+ Custom", lambda: self._quick((0.0, 1.0, 0.0)),
                                        tooltip="Adds a color you can change with its swatch")))
        if picking:
            w = QLabel("Picking: click a color on the image  ·  right-click / Esc to stop")
            w.setObjectName("warn")
            w.setWordWrap(True)
            lay.addWidget(w)

        targets = self.filter.get_targets()
        lay.addWidget(hrow(section(f"Colors to remove ({len(targets)})"),
                           *( [small_button("Clear all", self._clear)] if targets else [])))
        if not targets:
            lay.addWidget(muted("No colors yet — pick from the image or use a quick button."))
        for i, t in enumerate(targets):
            lay.addWidget(self._target_row(i, t))

        lay.addWidget(section("Edge (hard cut)"))
        lay.addWidget(self.param_widget("cut_edge", "Cut edge", suffix=" px"))
        lay.addWidget(muted("+ cuts deeper into the design, − keeps more around it"))
        lay.addWidget(self.param_widget("defringe", "Clean edge color (no halo)"))
        lay.addWidget(self.param_widget("edge_clean_strength", "Edge clean", suffix=" %"))
        lay.addWidget(self.param_widget("edge_clean_width", "Edge width", suffix=" px"))
        lay.addWidget(self.param_widget("despeckle", "Remove specks", suffix=" px"))
        lay.addWidget(self.param_widget("fill_holes", "Fill holes", suffix=" px"))
        lay.addWidget(self.param_widget("contiguous", "Contiguous (keep same color inside design)"))
        lay.addWidget(self.param_widget("invert_mask", "Invert (keep only these colors)"))
        lay.addWidget(self.param_widget("preview_mode", "Preview",
                                        labels={"result": "Result", "mask": "Mask (white = kept)",
                                                "original": "Original"}))

    def _target_row(self, i: int, t) -> QWidget:
        box = QFrame()
        box.setObjectName("subcard")
        v = QVBoxLayout(box)
        v.setContentsMargins(10, 8, 10, 8)
        v.setSpacing(6)
        sw = ColorButton(t.color)
        sw.colorChanged.connect(lambda c, idx=i: self._update(idx, color=c, rebuild=True))
        en = toggle(_hex(t.color), t.enabled, lambda val, idx=i: self._update(idx, enabled=val),
                    "Enable/disable this color")
        extra = [muted(f"{len(t.seeds)} pick{'s' if len(t.seeds) != 1 else ''}", wrap=False)] if t.seeds else []
        rm = icon_button("trash", "Stop removing this color", lambda idx=i: self._remove(idx), size=16)
        row = hrow(sw, en, *extra, stretch=True)
        row.layout().addWidget(rm)
        v.addWidget(row)
        tol = SliderRow("Tolerance", 0.0, 1.0, t.tolerance, decimals=2,
                        tooltip="How different a color may be and still be removed.\n"
                                "Raise it if specks, noise or a light edge remain.")
        tol.valueChanged.connect(lambda val, idx=i: self._update(idx, tolerance=val))
        v.addWidget(tol)
        return box

    # actions -------------------------------------------------------------------
    def add_color(self, color, seed=None, tolerance: float = 0.12) -> int:
        """Add a color; a pick close to an existing color extends that color instead."""
        lab = rgb_to_lab(np.array(color[:3], dtype=np.float32))
        for i, t in enumerate(self.filter.get_targets()):
            d = float(np.linalg.norm(rgb_to_lab(np.array(t.color, dtype=np.float32)) - lab))
            if d <= max(t.tolerance * 100.0, 3.0):
                if seed is not None:
                    self.filter.update_target(i, seeds=list(t.seeds) + [tuple(seed)])
                self.rebuild_later()
                self.modified()
                return i
        self.filter.add_target(tuple(color[:3]), tolerance, 0.0, seed=seed)
        self.rebuild_later()
        self.modified()
        return len(self.filter.get_targets()) - 1

    def _quick(self, color) -> None:
        self.filter.add_target(tuple(color), 0.12, 0.0)
        self.rebuild_later()
        self.modified()

    def _clear(self) -> None:
        self.filter.clear_targets()
        self.rebuild_later()
        self.modified()

    def _remove(self, i: int) -> None:
        self.filter.remove_target(i)
        self.rebuild_later()
        self.modified()

    def _update(self, i: int, rebuild: bool = False, **kw) -> None:
        self.filter.update_target(i, **kw)
        if rebuild:
            self.rebuild_later()
        self.modified()


# ====================================================================== halftone
SOURCE_LABELS = {"darkness": "Darkness (dark = big dots)", "lightness": "Lightness (light = big dots)",
                 "opacity": "Opacity (soft / semi-transparent areas)", "C": "Cyan separation",
                 "M": "Magenta separation", "Y": "Yellow separation", "K": "Black (K) separation"}
PATTERN_LABELS = {"round_dots": "Round dots", "square_dots": "Square dots", "diamond_dots": "Diamond dots",
                  "lines_h": "Lines — horizontal", "lines_v": "Lines — vertical", "lines_d45": "Lines — 45°",
                  "lines_d135": "Lines — 135°", "cross_hatch": "Cross hatch", "bayer": "Bayer dither",
                  "fm_stochastic": "Stochastic (FM)"}
ALGO_LABELS = {"am": "AM — dot size varies (classic)", "fm": "FM — dot count varies",
               "hybrid": "Hybrid — AM with slight randomness", "error_diffusion": "Error diffusion (uses FM)"}


class HalftoneCard(FilterCard):
    RAMP_W, RAMP_H = 320, 44

    def build_body(self, lay: QVBoxLayout) -> None:
        self._ramps: Dict[int, QLabel] = {}
        lay.addWidget(hrow(muted("Dots are solid, gaps fully transparent.", wrap=False),
                           small_button("View at 100%", self.host.view_actual_size,
                                        tooltip="Zoom to 1:1 to see the real dots")))
        lay.addWidget(self.param_widget("dpi", "Print DPI"))
        lay.addWidget(self.param_widget("global_angle", "Extra angle", suffix="°"))
        lay.addWidget(self.param_widget("invert", "Swap dots and gaps"))
        lay.addWidget(hrow(section("Screens"),
                           small_button("+ Screen", self._add_layer, "Screens combine: ink where any has a dot"),
                           small_button("CMYK preset", self._cmyk, "Four screens on C/M/Y/K at 15/75/0/45°")))
        layers = self.filter.get_layers()
        if not layers:
            lay.addWidget(muted("No screens — add one or use the CMYK preset."))
        for i, layer in enumerate(layers):
            lay.addWidget(self._screen(i, layer))

    def _dpi(self) -> float:
        return float(self.filter.get_param("dpi", 300))

    def _screen(self, i: int, layer: HalftoneLayer) -> QWidget:
        box = QFrame()
        box.setObjectName("subcard")
        v = QVBoxLayout(box)
        v.setContentsMargins(10, 8, 10, 10)
        v.setSpacing(6)
        dpi = self._dpi()
        title = QLabel(f"Screen {i + 1}")
        title.setStyleSheet("font-weight: 600;")
        en = QCheckBox()
        en.setChecked(layer.enabled)
        en.setToolTip("Enable/disable this screen")
        en.toggled.connect(lambda val: self._upd(i, "enabled", bool(val)))
        head = hrow(title, muted(f"{PATTERN_LABELS.get(layer.pattern.value, '')} · {layer.channel}", wrap=False))
        head.layout().addWidget(en)
        head.layout().addWidget(icon_button("trash", "Remove screen", lambda: self._remove_layer(i), size=16))
        v.addWidget(head)

        ramp = QLabel()
        ramp.setFixedSize(self.RAMP_W, self.RAMP_H)
        ramp.setToolTip("Tone 0% → 100% with this screen, at actual pixel size.\n"
                        "Dark = dot, light = empty (transparent).")
        self._ramps[i] = ramp
        self._draw_ramp(i)
        v.addWidget(ramp)

        v.addWidget(hrow(muted("Preset:", wrap=False),
                         *[small_button(n.split(" ")[0], lambda n=n: self._preset(i, n),
                                        f"{n}: {HALFTONE_PRESETS[n]['spacing']:.0f} px spacing")
                           for n in HALFTONE_PRESETS]))

        def slider(attr, label, lo, hi, dec, suffix, tip, value=None, to_model=None):
            cur = getattr(layer, attr) if value is None else value
            r = SliderRow(label, lo, hi, cur, decimals=dec, suffix=suffix, tooltip=tip)
            conv = to_model or (lambda x: x)
            r.valueChanged.connect(lambda val: self._upd(i, attr, conv(val)))
            v.addWidget(r)

        v.addWidget(section("Dots"))
        slider("frequency", "Dot spacing", 2, 60, 1, " px",
               f"Distance between dot centers = the biggest a dot can get.\n"
               f"Now {layer.frequency:.0f} LPI at {dpi:.0f} DPI.",
               value=layer.spacing_px(dpi), to_model=lambda px: dpi / max(px, 0.5))
        slider("dot_scale", "Dot size", 25, 200, 0, " %", "Bigger (>100) or smaller (<100) dots for the same tone.")
        slider("min_dot", "Smallest dot", 0, 50, 1, " %", "Dots smaller than this are dropped (unprintable).")
        slider("max_dot", "Largest dot", 10, 100, 0, " %", "Dots never grow past this — keeps gaps open.")
        slider("solid_above", "Solid above", 50, 100, 0, " %", "Tones at/above this print solid. 100 = never.")
        v.addWidget(labeled("Shape", combo(list(PATTERN_LABELS.items()), layer.pattern.value,
                                           lambda val: self._upd(i, "pattern", val, rebuild=True))))
        if layer.pattern.value in ("round_dots", "square_dots", "diamond_dots"):
            slider("stretch", "Stretch (oval)", 1, 4, 2, "×", "1 = regular, higher = elongated along the angle.")
        slider("angle", "Angle", 0, 180, 0, "°", "Rotation of the dot grid. 45° is least visible.")
        slider("offset_x", "Shift X", -30, 30, 1, " px", "Move the dot grid horizontally.")
        slider("offset_y", "Shift Y", -30, 30, 1, " px", "Move the dot grid vertically.")

        v.addWidget(section("Tone"))
        v.addWidget(labeled("Dot size from", combo(list(SOURCE_LABELS.items()), layer.channel,
                                                   lambda val: self._upd(i, "channel", val, rebuild=True)),
                            "What decides how big the dots are. Transparent pixels never get dots."))
        slider("contrast", "Contrast", -1, 1, 2, "", "+ = more difference between small and big dots.")
        slider("midtones", "Midtones", -1, 1, 2, "", "+ = bigger dots in mid tones.")
        v.addWidget(toggle("Invert tone", layer.invert_tone, lambda val: self._upd(i, "invert_tone", val),
                           "Big dots where they'd be small, and the other way around."))

        v.addWidget(section("Screen type"))
        v.addWidget(labeled("Algorithm", combo(list(ALGO_LABELS.items()), layer.algorithm.value,
                                               lambda val: self._upd(i, "algorithm", val, rebuild=True))))
        if layer.algorithm.value != "am" or layer.pattern.value in ("bayer", "fm_stochastic"):
            slider("size", "Grain", 1, 20, 1, " px", "Dot cluster size for FM / Stochastic and Bayer.")
        return box

    def _draw_ramp(self, i: int) -> None:
        layers = self.filter.get_layers()
        if i in self._ramps and 0 <= i < len(layers):
            ink = self.filter.ramp_preview(layers[i], self.RAMP_W, self.RAMP_H)
            self._ramps[i].setPixmap(QPixmap.fromImage(mask_to_qimage(ink)))

    def _upd(self, i: int, attr: str, value: Any, rebuild: bool = False) -> None:
        layers = self.filter.get_layers()
        if not 0 <= i < len(layers):
            return
        if attr == "pattern":
            value = HalftonePattern(value)
        elif attr == "algorithm":
            value = ScreeningAlgorithm(value)
        setattr(layers[i], attr, value)
        self.filter._update_layers_json()
        if rebuild:
            self.rebuild_later()
        else:
            self._draw_ramp(i)
        self.modified()

    def _set(self, name: str, value: Any) -> None:
        super()._set(name, value)
        if name in ("dpi", "global_angle", "invert"):
            for i in list(self._ramps):
                self._draw_ramp(i)

    def _preset(self, i: int, name: str) -> None:
        layers = self.filter.get_layers()
        if not 0 <= i < len(layers):
            return
        pr = HALFTONE_PRESETS[name]
        layers[i].frequency = self._dpi() / pr["spacing"]
        for k in ("min_dot", "max_dot", "solid_above", "dot_scale"):
            setattr(layers[i], k, pr[k])
        self.filter._update_layers_json()
        self.rebuild_later()
        self.modified()

    def _add_layer(self) -> None:
        self.filter.add_layer(HalftoneLayer())
        self.rebuild_later()
        self.modified()

    def _cmyk(self) -> None:
        self.filter._layers.clear()
        for ch, ang in [("K", 45), ("C", 15), ("M", 75), ("Y", 0)]:
            self.filter.add_layer(HalftoneLayer(angle=ang, frequency=45, channel=ch))
        self.rebuild_later()
        self.modified()

    def _remove_layer(self, i: int) -> None:
        self.filter.remove_layer(i)
        self.rebuild_later()
        self.modified()


# ====================================================================== white ink
class WhiteInkCard(FilterCard):
    SHOWN = {"preview_mode", "min_threshold", "fabric_color_r", "fabric_color_g", "fabric_color_b",
             "enabled", "density_curve"} | {f"{c}_{n}" for c in ("w1", "w2")
                                            for n in ("enabled", "mode", "choke_mm", "spread_mm")}

    def build_body(self, lay: QVBoxLayout) -> None:
        lay.addWidget(self.param_widget("preview_mode", "Preview",
                                        labels={"composite": "Composite", "white_only": "White only",
                                                "channels": "Channels (R=W1 G=W2)", "fabric_sim": "On fabric"}))
        for ch, title in (("w1", "White channel 1 (W1)"), ("w2", "White channel 2 (W2)")):
            box = QFrame()
            box.setObjectName("subcard")
            v = QVBoxLayout(box)
            v.setContentsMargins(10, 8, 10, 10)
            v.setSpacing(6)
            t = QLabel(title)
            t.setStyleSheet("font-weight: 600;")
            head = hrow(t)
            head.layout().addWidget(self.param_widget(f"{ch}_enabled", "On"))
            v.addWidget(head)
            v.addWidget(self.param_widget(f"{ch}_mode", "Mode",
                                          labels={"invaginate": "Invaginate (choke inside)",
                                                  "extend": "Extend (spread outside)", "normal": "Normal"}))
            v.addWidget(self.param_widget(f"{ch}_choke_mm", "Choke", suffix=" mm"))
            v.addWidget(self.param_widget(f"{ch}_spread_mm", "Spread", suffix=" mm"))
            lay.addWidget(box)
        lay.addWidget(self.param_widget("min_threshold", "Min white"))
        g = tuple(self.filter.get_param(f"fabric_color_{c}", 0.1) for c in "rgb")
        fb = ColorButton(g, "Garment color for the 'On fabric' preview")
        fb.colorChanged.connect(self._fabric)
        lay.addWidget(labeled("Fabric color", fb))
        for p in self.filter.PARAMETERS:
            if p.name not in self.SHOWN:
                w = self.param_widget(p.name)
                if w is not None:
                    lay.addWidget(w)
        lay.addWidget(muted("VF13 Pro: W1 = invaginate 0.20 mm, W2 = extend 0.20 mm."))

    def _fabric(self, c) -> None:
        for comp, val in zip("rgb", c):
            self.filter.set_param(f"fabric_color_{comp}", float(val))
        self.modified()


# ====================================================================== output (not a filter)
class OutputCard(Card):
    MODES = [("shade", "Turn into shades (blend with garment)"), ("threshold", "Cut (keep or drop, color unchanged)")]

    def __init__(self, settings: OutputSettings, on_change, collapsed: bool = False):
        super().__init__("Output", "no partial transparency", collapsed=collapsed)
        self.settings = settings
        self.on_change = on_change  # (field, value)
        lay = self.body_layout
        lay.addWidget(muted("Every exported pixel is fully transparent or fully opaque."))
        self.mode = combo(self.MODES, settings.mode, lambda v: self.on_change("mode", v),
                          "Shades: soft edges/shadows become opaque, colored as they'd look on the garment.\n"
                          "Cut: kept with their color, or removed.")
        lay.addWidget(labeled("Semi-transparent", self.mode))
        self.min = SliderRow("Min opacity", 0, 100, settings.min_opacity * 100, decimals=0, suffix=" %",
                             tooltip="Pixels less opaque than this become fully transparent.")
        self.min.valueChanged.connect(lambda v: self.on_change("min_opacity", v / 100.0))
        lay.addWidget(self.min)
        self.garment = ColorButton(settings.garment_color, "Shirt color the shades are blended with")
        self.garment.colorChanged.connect(lambda c: self.on_change("garment_color", tuple(c)))
        lay.addWidget(labeled("Garment color", self.garment))

    def sync(self, settings: OutputSettings) -> None:
        self.settings = settings
        for w in (self.mode, self.min):
            w.blockSignals(True)
        self.mode.setCurrentIndex(max(0, self.mode.findData(settings.mode)))
        self.min.setValue(settings.min_opacity * 100)
        for w in (self.mode, self.min):
            w.blockSignals(False)
        self.garment.set_color(settings.garment_color)


# ====================================================================== edit (select & paint)
class EditCard(FilterCard):
    """Tool palette + options + selection actions for the Edit filter."""

    TOOL_ROWS = [("Select", ["hand", "rect", "ellipse", "lasso", "polygon", "wand"]),
                 ("Paint", ["brush", "eraser", "bucket", "eyedropper"])]

    def __init__(self, filt, index, host, collapsed=False):
        super().__init__(filt, index, host, collapsed)
        tc = host.tools
        tc.selectionChanged.connect(self._on_selection)   # bound to this card: auto-disconnects
        tc.colorChanged.connect(self._on_color)
        tc.sizeChanged.connect(self._on_size)

    def build_body(self, lay: QVBoxLayout) -> None:
        from PySide6.QtWidgets import QToolButton, QGridLayout
        from PySide6.QtCore import QSize
        from impresionrip.qt_ui.tools import TOOL_NAMES, TOOL_HINTS
        from impresionrip.qt_ui.widgets import themed_icon
        tc = self.host.tools
        active = self.host.edit_index == self.index and tc.active
        current = tc.tool if active else None
        self._sel_buttons = []

        # ---- tool palette
        for title, names in self.TOOL_ROWS:
            row = QWidget()
            h = QHBoxLayout(row)
            h.setContentsMargins(0, 0, 0, 0)
            h.setSpacing(4)
            lbl = muted(title, wrap=False)
            lbl.setFixedWidth(44)
            h.addWidget(lbl)
            for name in names:
                b = QToolButton()
                b.setIcon(themed_icon({"rect": "sel_rect", "ellipse": "sel_ellipse"}.get(name, name)))
                b.setIconSize(QSize(20, 20))
                b.setCheckable(True)
                b.setChecked(current == name or (current is None and False))
                b.setToolTip(f"{TOOL_NAMES[name]}\n{TOOL_HINTS[name]}")
                b.setCursor(Qt.CursorShape.PointingHandCursor)
                b.clicked.connect(lambda _=False, n=name: self._pick_tool(n))
                h.addWidget(b)
            h.addStretch(1)
            lay.addWidget(row)
        hint = QLabel(TOOL_HINTS.get(current, "") if current else
                      "Pick a tool to start editing. Middle-drag or Space+drag pans while a tool is active.")
        hint.setObjectName("warn" if current else "muted")
        hint.setWordWrap(True)
        lay.addWidget(hint)

        # ---- options
        lay.addWidget(section("Tool options"))
        self._size = SliderRow("Size", 1, 300, tc.size, decimals=0, suffix=" px",
                               tooltip="Brush / eraser size.  [ and ] change it while painting.")
        self._size.valueChanged.connect(tc.set_size)
        lay.addWidget(self._size)
        tol = SliderRow("Tolerance", 0, 1, tc.tol, decimals=2,
                        tooltip="Magic wand / paint bucket: how different a color may be and still be included.")
        tol.valueChanged.connect(lambda v: setattr(tc, "tol", float(v)))
        lay.addWidget(tol)
        lay.addWidget(toggle("Contiguous (wand / bucket)", tc.contiguous,
                             lambda v: setattr(tc, "contiguous", v),
                             "On: only connected pixels.  Off: every similar pixel in the image."))
        self._color = ColorButton(tc.color, "Brush / fill color (the eyedropper sets it from the image)")
        self._color.colorChanged.connect(tc.set_color)
        lay.addWidget(labeled("Color", self._color))

        # ---- selection
        has_sel = tc.has_selection() and active
        lay.addWidget(section("Selection"))
        lay.addWidget(hrow(small_button("Select all", self._wrap(tc.select_all), "Ctrl+A"),
                           small_button("Invert", self._wrap(tc.invert), "Ctrl+Shift+I"),
                           small_button("Deselect", self._wrap(tc.deselect), "Ctrl+D")))
        acts = [small_button("Delete", self._wrap(tc.delete_selection), "Make the selection transparent (Del)"),
                small_button("Fill", self._wrap(tc.fill_selection), "Fill the selection with the color"),
                small_button("Keep only", self._wrap(tc.keep_selection),
                             "Everything outside the selection becomes transparent")]
        for b in acts:
            b.setEnabled(has_sel)
            self._sel_buttons.append(b)
        lay.addWidget(hrow(*acts))

        # ---- recorded edits
        ops = self.filter.get_ops()
        from impresionrip.core.filters.edit import OP_LABELS
        lay.addWidget(hrow(section(f"Edits ({len(ops)})"),
                           *([small_button("Undo last", self._undo_last, "Remove the most recent edit"),
                              small_button("Clear all", self._clear_all)] if ops else [])))
        if not ops:
            lay.addWidget(muted("No edits yet."))
        for i, op in list(enumerate(ops))[-6:]:
            lay.addWidget(muted(f"{i + 1}.  {OP_LABELS.get(op.get('op'), op.get('op'))}", wrap=False))

    def _wrap(self, fn):
        def run():
            if self.host.edit_index != self.index:
                self.host.set_edit_tool(self.index, self.host.tools.tool or "hand")
            fn()
        return run

    def _pick_tool(self, name: str) -> None:
        self.host.set_edit_tool(self.index, name)

    def _undo_last(self) -> None:
        if self.filter.remove_last():
            self.rebuild_later()
            self.modified()

    def _clear_all(self) -> None:
        self.filter.clear_ops()
        self.rebuild_later()
        self.modified()

    # ---- live updates from the tool controller
    def _on_selection(self, has: bool) -> None:
        active = self.host.edit_index == self.index
        for b in getattr(self, "_sel_buttons", []):
            try:
                b.setEnabled(bool(has and active))
            except RuntimeError:
                pass

    def _on_color(self, color) -> None:
        try:
            self._color.set_color(color)
        except (RuntimeError, AttributeError):
            pass

    def _on_size(self, size) -> None:
        try:
            self._size.setValue(size)
        except (RuntimeError, AttributeError):
            pass


def create_card(filt: Filter, index: int, host, collapsed: bool = False) -> FilterCard:
    from impresionrip.core.filters import EditFilter
    if isinstance(filt, EditFilter):
        return EditCard(filt, index, host, collapsed)
    if isinstance(filt, ColorTransparencyFilter):
        return TransparencyCard(filt, index, host, collapsed)
    if isinstance(filt, HalftoneFilter):
        return HalftoneCard(filt, index, host, collapsed)
    if isinstance(filt, WhiteInkFilter):
        return WhiteInkCard(filt, index, host, collapsed)
    return FilterCard(filt, index, host, collapsed)
