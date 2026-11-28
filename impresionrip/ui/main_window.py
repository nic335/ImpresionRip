"""Main window and application UI."""

from __future__ import annotations
import dearpygui.dearpygui as dpg
import numpy as np
import os
import time
import traceback
from typing import Optional, List, Any, Callable, Sequence
from pathlib import Path

from impresionrip.core import (ImageModel, Project, export_png, export_separations,
                               get_builtin_profiles, PrinterProfile)
from impresionrip.core.filters import (ColorTransparencyFilter, HalftoneFilter, WhiteInkFilter,
                                       SharpeningFilter, NoiseReductionFilter, InkLimitingFilter,
                                       LinearizationFilter)
from impresionrip.ui.image_view import ImageView
from impresionrip.ui.controls import create_filter_panel, ColorTransparencyPanel, FILTER_MODIFIED
from impresionrip.ui.project_dialog import WorkflowWizard
from impresionrip.ui import native_dialogs
from impresionrip.core.filters.color_transparency import detect_background_color, sample_color


VIEWPORT_TITLE = "ImpresionRip - Fabric Printing Processor"

IMAGE_EXTENSIONS = [".png", ".jpg", ".jpeg", ".tif", ".tiff", ".bmp", ".webp"]

ADDABLE_FILTERS = [
    ("Color Transparency", ColorTransparencyFilter),
    ("Halftone / Screening", HalftoneFilter),
    ("White Ink Underbase", WhiteInkFilter),
    ("Sharpening", SharpeningFilter),
    ("Noise Reduction", NoiseReductionFilter),
    ("Ink Limiting", InkLimitingFilter),
    ("Linearization", LinearizationFilter),
]

# Seconds to wait after the last change before reprocessing (keeps sliders responsive)
REPROCESS_DEBOUNCE = 0.15
SIDEBAR_WIDTH = 470


def _ensure_extension(path: str, ext: str) -> str:
    """Make sure a save path ends with ext (DPG can append '.*' from the filter)."""
    if path.endswith(".*"):
        path = path[:-2]
    if not path.lower().endswith(ext):
        path += ext
    return path


class MainWindow:
    """Main application window."""

    def __init__(self):
        self.model = ImageModel()
        self.project: Optional[Project] = None
        self.current_file: Optional[str] = None      # last opened image
        self.project_path: Optional[str] = None      # where the project is saved
        self.printer_profile: Optional[PrinterProfile] = None

        # UI components
        self.original_view: Optional[ImageView] = None
        self.processed_view: Optional[ImageView] = None
        self.filter_panels: List = []
        self.wizard: Optional[WorkflowWizard] = None

        # State
        self.sync_views: bool = True
        self.eyedropper_active: bool = False
        self.eyedropper_target_filter: int = -1
        self._needs_refresh: bool = False
        self._needs_panel_rebuild: bool = False
        self._last_change: float = 0.0
        self._syncing: bool = False
        self._snapshot_pending: bool = False  # record slider changes for undo

        # DPG tags
        self.primary_window_tag = "primary_window"
        self.status_bar_tag = "status_bar"
        self.filter_list_tag = "filter_list"

    # ------------------------------------------------------------------ UI build
    def create_ui(self) -> None:
        """Create the complete UI."""
        dpg.create_viewport(title=VIEWPORT_TITLE,
                            width=1400, height=900, resizable=True)
        self._setup_theme()

        with dpg.window(label="ImpresionRip", tag=self.primary_window_tag,
                        no_close=True, no_collapse=True, no_move=True,
                        no_resize=True, no_title_bar=True, menubar=True):
            self._create_menu_bar()
            self._create_toolbar()

            with dpg.group(horizontal=True):
                # Original view
                with dpg.child_window(tag="original_panel", width=500, height=500, border=True,
                                      no_scrollbar=True):
                    dpg.add_text("Original", color=(160, 160, 160))
                    self.original_view = ImageView(
                        "Original View", width=480, height=460,
                        on_zoom_change=lambda z: self._sync_from(self.original_view),
                        on_pan_change=lambda x, y: self._sync_from(self.original_view),
                        on_pixel_hover=self._on_pixel_hover_original,
                        on_file_drop=self._on_file_drop)
                    self.original_view.create_ui(dpg.last_container())

                # Processed view
                with dpg.child_window(tag="processed_panel", width=500, height=500, border=True,
                                      no_scrollbar=True):
                    dpg.add_text("Processed", color=(160, 160, 160))
                    self.processed_view = ImageView(
                        "Processed View", width=480, height=460,
                        on_zoom_change=lambda z: self._sync_from(self.processed_view),
                        on_pan_change=lambda x, y: self._sync_from(self.processed_view),
                        on_pixel_hover=self._on_pixel_hover_processed,
                        on_file_drop=self._on_file_drop)
                    self.processed_view.create_ui(dpg.last_container())

                # Filter sidebar (full height)
                with dpg.child_window(tag="filter_sidebar", width=-1, height=500, border=True):
                    self._create_filter_controls()

            dpg.add_text("Ready - Open an image to start", tag=self.status_bar_tag)

        for view in (self.original_view, self.processed_view):
            view.on_pixel_click = lambda x, y, p, v=view: self._on_view_click(v, x, y, p)
            view.on_right_click = self.stop_picking
        dpg.set_viewport_resize_callback(lambda: self._layout())

        self.model.register_callback(self._on_model_change)
        self._register_shortcuts()

        dpg.setup_dearpygui()
        dpg.show_viewport()
        dpg.set_primary_window(self.primary_window_tag, True)
        self._layout()

    def _layout(self) -> None:
        """Size the two image views and the filter sidebar to the window."""
        vw = max(800, dpg.get_viewport_client_width())
        vh = max(500, dpg.get_viewport_client_height())
        sidebar = SIDEBAR_WIDTH
        top, bottom = 62, 30            # menu + toolbar, status line
        h = vh - top - bottom
        view_w = max(200, (vw - sidebar - 40) // 2)
        for panel, view in (("original_panel", self.original_view),
                            ("processed_panel", self.processed_view)):
            dpg.configure_item(panel, width=view_w, height=h)
            view.set_size(view_w - 18, h - 42)
        dpg.configure_item("filter_sidebar", height=h)
        self._update_views()

    def _setup_theme(self) -> None:
        """Setup dark professional theme."""
        with dpg.theme() as global_theme:
            with dpg.theme_component(dpg.mvAll):
                core = dpg.mvThemeCat_Core
                for col, val in [
                    (dpg.mvThemeCol_WindowBg, (30, 30, 35)),
                    (dpg.mvThemeCol_ChildBg, (35, 35, 40)),
                    (dpg.mvThemeCol_FrameBg, (45, 45, 50)),
                    (dpg.mvThemeCol_FrameBgHovered, (55, 55, 60)),
                    (dpg.mvThemeCol_FrameBgActive, (65, 65, 70)),
                    (dpg.mvThemeCol_Button, (60, 60, 70)),
                    (dpg.mvThemeCol_ButtonHovered, (80, 80, 90)),
                    (dpg.mvThemeCol_ButtonActive, (100, 100, 110)),
                    (dpg.mvThemeCol_Header, (50, 50, 60)),
                    (dpg.mvThemeCol_HeaderHovered, (70, 70, 80)),
                    (dpg.mvThemeCol_HeaderActive, (90, 90, 100)),
                    (dpg.mvThemeCol_Text, (220, 220, 220)),
                ]:
                    dpg.add_theme_color(col, val, category=core)
                dpg.add_theme_style(dpg.mvStyleVar_FrameRounding, 4, category=core)
                dpg.add_theme_style(dpg.mvStyleVar_WindowRounding, 4, category=core)
                dpg.add_theme_style(dpg.mvStyleVar_ChildRounding, 4, category=core)
        dpg.bind_theme(global_theme)

    def _create_menu_bar(self) -> None:
        """Create application menu bar."""
        with dpg.menu_bar(parent=self.primary_window_tag):
            with dpg.menu(label="File"):
                dpg.add_menu_item(label="New Image", shortcut="Ctrl+N", callback=self._new_image)
                dpg.add_menu_item(label="Open Image...", shortcut="Ctrl+O", callback=self._open_image)
                dpg.add_separator()
                dpg.add_menu_item(label="Open Project...", shortcut="Ctrl+Shift+O", callback=self._open_project)
                dpg.add_menu_item(label="Save Project", shortcut="Ctrl+S", callback=self._save_project)
                dpg.add_menu_item(label="Save Project As...", callback=self._save_project_as)
                dpg.add_separator()
                dpg.add_menu_item(label="Export PNG...", shortcut="Ctrl+E", callback=self._export_png)
                dpg.add_menu_item(label="Export Separations...", callback=self._export_separations)
                dpg.add_separator()
                dpg.add_menu_item(label="Exit", callback=self._exit_app)

            with dpg.menu(label="Edit"):
                dpg.add_menu_item(label="Undo", shortcut="Ctrl+Z", callback=self._undo)
                dpg.add_menu_item(label="Redo", shortcut="Ctrl+Y", callback=self._redo)
                dpg.add_separator()
                dpg.add_menu_item(label="Preferences...", callback=self._show_preferences)

            with dpg.menu(label="View"):
                dpg.add_menu_item(label="Fit Both", callback=self._fit_both)
                dpg.add_menu_item(label="Fit Original", callback=lambda: self.original_view.fit_to_window())
                dpg.add_menu_item(label="Fit Processed", callback=lambda: self.processed_view.fit_to_window())
                dpg.add_menu_item(label="1:1 Zoom", callback=self._zoom_1_to_1)
                dpg.add_separator()
                dpg.add_menu_item(label="Sync Views", check=True, default_value=True,
                                  callback=lambda s, a: setattr(self, "sync_views", a))
                dpg.add_menu_item(label="Checkerboard", check=True, default_value=True,
                                  callback=self._toggle_checkerboard)

            with dpg.menu(label="Filters"):
                for label, cls in ADDABLE_FILTERS:
                    dpg.add_menu_item(label=f"Add {label}",
                                      callback=lambda s, a, u: self._add_filter(u), user_data=cls)

            with dpg.menu(label="Printer"):
                dpg.add_menu_item(label="VF13 Pro Panda Setup Wizard...", callback=self._vf13_setup_wizard)
                dpg.add_menu_item(label="Load Printer Profile...", callback=self._load_printer_profile)
                dpg.add_separator()
                for _pid, profile in get_builtin_profiles().items():
                    dpg.add_menu_item(label=profile.name, user_data=profile,
                                      callback=lambda s, a, u: self._apply_printer_profile(u))

            with dpg.menu(label="Help"):
                dpg.add_menu_item(label="Keyboard Shortcuts", callback=self._show_shortcuts)
                dpg.add_menu_item(label="About", callback=self._show_about)

    def _create_toolbar(self) -> None:
        """Create toolbar."""
        with dpg.group(horizontal=True, parent=self.primary_window_tag):
            dpg.add_button(label="Open", callback=self._open_image)
            dpg.add_button(label="Save", callback=self._save_project)
            dpg.add_button(label="Export PNG", callback=self._export_png)
            dpg.add_spacer(width=12)
            dpg.add_button(label="Undo", callback=self._undo)
            dpg.add_button(label="Redo", callback=self._redo)
            dpg.add_spacer(width=12)
            dpg.add_button(label="Fit", callback=self._fit_both)
            dpg.add_button(label="1:1", callback=self._zoom_1_to_1)
            dpg.add_spacer(width=12)
            dpg.add_text("Zoom:")
            dpg.add_combo(items=["25%", "50%", "75%", "100%", "150%", "200%", "Fit"],
                          default_value="Fit", width=80, tag="zoom_combo",
                          callback=lambda s, a: self._set_zoom_preset(a))

    def _create_filter_controls(self) -> None:
        """Create filter sidebar."""
        with dpg.group(horizontal=True):
            dpg.add_text("Filters", color=(110, 190, 255))
            dpg.add_button(label="+ Add Filter", tag="add_filter_button",
                           callback=self._show_add_filter_menu)
            dpg.add_button(label="Collapse all", small=True,
                           callback=lambda: self._set_all_panels_open(False))
            dpg.add_button(label="Expand all", small=True,
                           callback=lambda: self._set_all_panels_open(True))
        dpg.add_text("Filters run top to bottom. Hover any control for help.",
                     color=(150, 150, 150))
        self._create_output_controls()
        dpg.add_separator()
        dpg.add_child_window(tag=self.filter_list_tag, height=-1, border=False)
        self._refresh_filter_panels()

    # ------------------------------------------------------------------ output (PNG) settings
    OUTPUT_MODE_LABELS = {
        "shade": "Turn into shades (blend with garment)",
        "threshold": "Cut (keep or drop, color unchanged)",
    }

    def _create_output_controls(self) -> None:
        """Final stage settings: no pixel may be partially transparent."""
        out = self.model.output
        with dpg.collapsing_header(label="Output: no partial transparency", default_open=True,
                                   tag="output_header"):
            dpg.add_text("Every pixel is fully transparent or fully opaque.",
                         color=(150, 150, 150))
            back = {v: k for k, v in self.OUTPUT_MODE_LABELS.items()}
            dpg.add_combo(label="Semi-transparent", tag="output_mode", width=-150,
                          items=list(self.OUTPUT_MODE_LABELS.values()),
                          default_value=self.OUTPUT_MODE_LABELS[out.mode],
                          callback=lambda s, a: self._set_output("mode", back.get(a, "shade")))
            self._tip("Shades: a soft edge or shadow becomes opaque, colored as it would look on "
                      "the garment.\nCut: it is either kept with its color, or removed.")
            dpg.add_slider_float(label="Min opacity %", tag="output_min", width=-150,
                                 default_value=out.min_opacity * 100, min_value=0.0, max_value=100.0,
                                 format="%.0f", callback=lambda s, a: self._set_output("min_opacity", a / 100.0))
            self._tip("Pixels less opaque than this become fully transparent.\nCtrl+click to type.")
            g = out.garment_color
            dpg.add_color_edit(label="Garment color", tag="output_garment", no_alpha=True,
                               default_value=(int(g[0] * 255), int(g[1] * 255), int(g[2] * 255), 255),
                               callback=lambda s, a: self._set_output("garment_color", a))
            self._tip("Shirt color the shades are blended with (Turn into shades mode).")

    @staticmethod
    def _tip(text: str) -> None:
        with dpg.tooltip(dpg.last_item()):
            dpg.add_text(text, wrap=320)

    def _set_output(self, field: str, value: Any) -> None:
        if field == "garment_color":
            vals = [float(c) for c in value[:3]]
            if any(v > 1.0 for v in vals):
                vals = [v / 255.0 for v in vals]
            value = tuple(vals)
        setattr(self.model.output, field, value)
        self._mark_dirty()

    def _sync_output_controls(self) -> None:
        """Push model.output values into the widgets (after opening a project)."""
        out = self.model.output
        if dpg.does_item_exist("output_mode"):
            dpg.set_value("output_mode", self.OUTPUT_MODE_LABELS[out.mode])
            dpg.set_value("output_min", out.min_opacity * 100)
            dpg.set_value("output_garment", [c * 255 for c in out.garment_color] + [255])

    def _set_all_panels_open(self, open_: bool) -> None:
        for i in range(len(self.filter_panels)):
            tag = f"filter_{i}_header"
            if dpg.does_item_exist(tag):
                dpg.set_value(tag, open_)

    def _refresh_filter_panels(self) -> None:
        """Rebuild filter panels from model (keeps each panel's open/closed state)."""
        if not dpg.does_item_exist(self.filter_list_tag):
            return
        open_state = {}
        for i, panel in enumerate(self.filter_panels):
            tag = f"filter_{i}_header"
            if dpg.does_item_exist(tag):
                open_state[id(panel.filter)] = dpg.get_value(tag)
        dpg.delete_item(self.filter_list_tag, children_only=True)
        self.filter_panels.clear()

        filters = self.model.filter_chain.get_all_filters()
        if not filters:
            dpg.add_text("No filters yet. Click '+ Add Filter' to add one.",
                         parent=self.filter_list_tag, color=(150, 150, 150), wrap=420)
            if not self.model.has_image:
                dpg.add_text("Tip: open an image first (Ctrl+O).",
                             parent=self.filter_list_tag, color=(150, 150, 150))
        for i, filter_obj in enumerate(filters):
            panel = create_filter_panel(filter_obj, i, self)
            panel.create_ui(self.filter_list_tag)
            if id(filter_obj) in open_state:
                dpg.set_value(f"filter_{i}_header", open_state[id(filter_obj)])
            self.filter_panels.append(panel)

    # ------------------------------------------------------------------ dialogs
    def _show_file_dialog(self, tag: str, callback: Callable[[str], None],
                          extensions: Sequence[str] = (), directory: bool = False,
                          default_filename: str = "", label: str = "Select File",
                          save: bool = False) -> None:
        """Show a file dialog. callback receives the chosen path.

        Uses the native Windows dialog when available: DearPyGui's own dialog
        garbles accented names (é, è, ç...) so those files could not be opened.
        """
        def _run(path: str) -> None:
            if path:
                try:
                    callback(path)
                except Exception as e:
                    traceback.print_exc()
                    self._update_status(f"Error: {e}")

        start_dir = os.path.dirname(self.current_file) if self.current_file else os.path.expanduser("~")

        plain_exts = [e for e in extensions if e.startswith(".") and "{" not in e]
        if directory:
            path = native_dialogs.choose_folder(label, window_title=VIEWPORT_TITLE)
        elif save:
            path = native_dialogs.save_file(label, plain_exts, filter_label=label,
                                            start_dir=start_dir, default_filename=default_filename,
                                            window_title=VIEWPORT_TITLE)
        else:
            path = native_dialogs.open_file(label, plain_exts, filter_label=label,
                                            start_dir=start_dir, window_title=VIEWPORT_TITLE)
        if path is not None:  # native dialog was shown ("" means cancelled)
            _run(path)
            return

        # Fallback (non-Windows): DearPyGui's built-in dialog
        if dpg.does_item_exist(tag):
            dpg.delete_item(tag)

        def _cb(sender, app_data):
            _run((app_data or {}).get("file_path_name", ""))

        kwargs = dict(label=label, directory_selector=directory, show=True, modal=True,
                      width=820, height=500, default_path=start_dir, callback=_cb, tag=tag)
        if default_filename:
            kwargs["default_filename"] = default_filename
        with dpg.file_dialog(**kwargs):
            if not directory:
                for ext in extensions:
                    dpg.add_file_extension(ext, color=(150, 255, 150, 255))
                dpg.add_file_extension(".*")

    def _show_info_window(self, tag: str, title: str, lines: List[str],
                          width: int = 460, height: int = 0) -> None:
        """Show a simple modal message window with a Close button."""
        if dpg.does_item_exist(tag):
            dpg.delete_item(tag)
        vw = dpg.get_viewport_client_width()
        vh = dpg.get_viewport_client_height()
        h = height or (90 + 22 * len(lines))
        with dpg.window(label=title, tag=tag, modal=True, no_collapse=True,
                        width=width, height=h,
                        pos=(max(0, (vw - width) // 2), max(0, (vh - h) // 3)),
                        on_close=lambda: dpg.delete_item(tag)):
            for line in lines:
                dpg.add_text(line, wrap=width - 30)
            dpg.add_spacer(height=6)
            dpg.add_button(label="Close", width=80, callback=lambda: dpg.delete_item(tag))

    # ------------------------------------------------------------------ model events
    def _on_model_change(self, event: str) -> None:
        """Model changed: schedule work for the main loop (avoids work on callback threads)."""
        if event in ("processed_changed", "preview_changed"):
            return  # produced by our own reprocess in tick()
        if event in ("filter_added", "filter_removed", "filter_moved", "cleared", "image_changed"):
            self._needs_panel_rebuild = True
        self._needs_refresh = True
        self._last_change = time.monotonic()

    def _mark_dirty(self, rebuild_panels: bool = False) -> None:
        self.model._dirty = True
        self.model._preview_dirty = True
        self._needs_refresh = True
        self._needs_panel_rebuild = self._needs_panel_rebuild or rebuild_panels
        self._last_change = time.monotonic()

    def tick(self) -> None:
        """Per-frame work: rebuild panels and reprocess the image when needed."""
        if self._needs_panel_rebuild:
            self._needs_panel_rebuild = False
            self._refresh_filter_panels()

        if not self._needs_refresh or time.monotonic() - self._last_change < REPROCESS_DEBOUNCE:
            return
        self._needs_refresh = False

        if self._snapshot_pending:
            # One undo step per burst of edits (e.g. a whole slider drag)
            self._snapshot_pending = False
            self.model.filter_chain._save_state()

        if not self.model.has_image:
            self.original_view.clear_image()
            self.processed_view.clear_image()
            self._update_status()
            return

        try:
            self._update_status("Processing...")
            self.model.force_reprocess()
        except Exception as e:
            traceback.print_exc()
            self._update_status(f"Filter error: {e}")
            return
        self._update_views()
        self._update_status()

    def _update_views(self) -> None:
        if self.model.preview_original is not None:
            self.original_view.set_image(self.model.preview_original)
        if self.model.preview_processed is not None:
            self.processed_view.set_image(self.model.preview_processed)
        self.original_view.render()
        self.processed_view.render()

    # ------------------------------------------------------------------ view sync / hover
    def _sync_from(self, source: ImageView) -> None:
        if not self.sync_views or self._syncing or not (self.original_view and self.processed_view):
            return
        target = self.processed_view if source is self.original_view else self.original_view
        if target.state.image_width == 0:
            return
        self._syncing = True
        try:
            target.sync_from(source)
        finally:
            self._syncing = False

    def _on_pixel_hover_original(self, x: int, y: int, pixel: tuple) -> None:
        r, g, b, a = pixel
        prefix = "EYEDROPPER - click to pick | " if self.eyedropper_active else ""
        dpg.set_value(self.status_bar_tag,
                      f"{prefix}Original: ({x}, {y})  RGB=({r:.3f}, {g:.3f}, {b:.3f})  A={a:.3f}")

    def _on_pixel_hover_processed(self, x: int, y: int, pixel: tuple) -> None:
        r, g, b, a = pixel
        dpg.set_value(self.status_bar_tag,
                      f"Processed: ({x}, {y})  RGB=({r:.3f}, {g:.3f}, {b:.3f})  A={a:.3f}")

    # ------------------------------------------------------------------ color picking
    def is_picking(self, index: int) -> bool:
        return self.eyedropper_active and self.eyedropper_target_filter == index

    def toggle_picking(self, index: int) -> None:
        if self.is_picking(index):
            self.stop_picking()
            return
        if not self.model.has_image:
            self._update_status("Open an image first, then pick colors.")
            return
        self.eyedropper_active = True
        self.eyedropper_target_filter = index
        self._refresh_panel(index)
        self._update_status("Picking: click a color in either view (right-click or Esc to stop)")

    def stop_picking(self) -> None:
        if not self.eyedropper_active:
            return
        idx = self.eyedropper_target_filter
        self.eyedropper_active = False
        self.eyedropper_target_filter = -1
        self._refresh_panel(idx)
        self._update_status("Stopped picking")

    def _refresh_panel(self, index: int) -> None:
        if 0 <= index < len(self.filter_panels):
            self.filter_panels[index]._rebuild()

    def _on_view_click(self, view: ImageView, x: int, y: int, pixel: tuple) -> None:
        """Click on an image view: in pick mode, remove the clicked color."""
        if not self.eyedropper_active:
            return
        idx = self.eyedropper_target_filter
        panel = self.filter_panels[idx] if 0 <= idx < len(self.filter_panels) else None
        if not isinstance(panel, ColorTransparencyPanel):
            self.stop_picking()
            return
        original = self.model.original
        if original is None or view.state.image_width == 0:
            return
        # Map preview coords to the full-resolution original and sample a small area there
        fx = (x + 0.5) / view.state.image_width
        fy = (y + 0.5) / view.state.image_height
        oh, ow = original.shape[:2]
        ox = int(np.clip(fx * ow, 0, ow - 1))
        oy = int(np.clip(fy * oh, 0, oh - 1))
        color = sample_color(original, ox, oy, radius=max(1, ow // 1000))
        panel.add_color(color, seed=(fx, fy))
        r, g, b = color
        self._update_status(f"Removing color #{int(r*255):02X}{int(g*255):02X}{int(b*255):02X} "
                            f"- click more colors, right-click/Esc to stop")

    def auto_background(self, index: int) -> None:
        panel = self.filter_panels[index] if 0 <= index < len(self.filter_panels) else None
        if not isinstance(panel, ColorTransparencyPanel) or self.model.original is None:
            self._update_status("Open an image first.")
            return
        color = detect_background_color(self.model.original)
        panel.filter.set_param("contiguous", True)
        panel.filter.add_target(color, 0.12, 0.0)
        panel.refresh()
        self._on_filter_param_change(index, FILTER_MODIFIED, None)
        r, g, b = color
        self._update_status(f"Auto background: removing #{int(r*255):02X}{int(g*255):02X}{int(b*255):02X} "
                            f"connected to the image border")

    # ------------------------------------------------------------------ panel host interface
    def filter_count(self) -> int:
        return len(self.model.filter_chain.get_all_filters())

    def on_param_change(self, index: int, param: Optional[str], value: Any) -> None:
        self._on_filter_param_change(index, param, value)

    def on_enable_change(self, index: int, enabled: bool) -> None:
        self.model.set_filter_enabled(index, enabled)
        self._snapshot_pending = True
        self._needs_panel_rebuild = True  # header shows "(off)"

    def on_remove(self, index: int) -> None:
        if self.eyedropper_active:
            self.stop_picking()
        self.model.remove_filter(index)
        self._update_status("Filter removed (Ctrl+Z to undo)")

    def on_move(self, index: int, delta: int) -> None:
        target = index + delta
        if 0 <= target < self.filter_count():
            if self.eyedropper_active:
                self.stop_picking()
            self.model.move_filter(index, target)
            self._update_status("Filter moved")

    # ------------------------------------------------------------------ filters
    def _on_filter_param_change(self, index: int, param: Optional[str], value: Any) -> None:
        if param is FILTER_MODIFIED:
            self._mark_dirty()
        else:
            self.model.update_filter_param(index, param, value)
        self._snapshot_pending = True

    def _add_filter(self, filter_class) -> None:
        if dpg.does_item_exist("add_filter_popup"):
            dpg.delete_item("add_filter_popup")
        self.stop_picking()
        self.model.add_filter(filter_class())
        self._update_status(f"Added filter: {filter_class.DISPLAY_NAME}")

    def _show_add_filter_menu(self) -> None:
        """Show popup menu for adding filters, next to the button."""
        tag = "add_filter_popup"
        if dpg.does_item_exist(tag):
            dpg.delete_item(tag)
        x, y = dpg.get_item_rect_min("add_filter_button")
        with dpg.window(tag=tag, popup=True, no_title_bar=True, autosize=True,
                        pos=(x, y + 24)):
            dpg.add_text("Add filter:", color=(160, 160, 160))
            for label, cls in ADDABLE_FILTERS:
                dpg.add_selectable(label=label, user_data=cls,
                                   callback=lambda s, a, u: self._add_filter(u))

    # ------------------------------------------------------------------ file actions
    def _new_image(self) -> None:
        self.model.clear()
        self.current_file = None
        self.project = None
        self.project_path = None
        self._mark_dirty(rebuild_panels=True)
        self._update_status("New image - open an image to start")

    def _load_image(self, path: str) -> None:
        if self.model.load_from_file(path):
            self.current_file = path
            self._update_status(f"Loaded: {Path(path).name}")
        else:
            self._update_status(f"Could not open image: {Path(path).name}")

    def _on_file_drop(self, path: str) -> None:
        self._load_image(path)

    def _open_image(self) -> None:
        self._show_file_dialog("file_dialog_open", self._load_image,
                               extensions=["Images{" + ",".join(IMAGE_EXTENSIONS) + "}"] + IMAGE_EXTENSIONS,
                               label="Open Image")

    def _open_project(self) -> None:
        def load(path: str) -> None:
            project = Project.load(path)
            if project and project.apply_to_model(self.model):
                self.project = project
                self.project_path = path
                self._sync_output_controls()
                self._mark_dirty(rebuild_panels=True)
                self._update_status(f"Loaded project: {Path(path).name}")
            else:
                self._update_status(f"Could not open project: {Path(path).name}")
        self._show_file_dialog("file_dialog_project_open", load, extensions=[".irip"],
                               label="Open Project")

    def _save_project(self) -> None:
        if self.project_path:
            self._write_project(self.project_path)
        else:
            self._save_project_as()

    def _write_project(self, path: str) -> None:
        if not self.model.has_image:
            self._update_status("Nothing to save - open an image first")
            return
        name = Path(self.current_file).name if self.current_file else Path(path).stem
        self.project = Project.from_model(self.model, name)
        if self.project.save(path):
            self.project_path = path
            self._update_status(f"Project saved: {Path(path).name}")
        else:
            self._update_status("Error saving project")

    def _save_project_as(self) -> None:
        if not self.model.has_image:
            self._update_status("Nothing to save - open an image first")
            return
        default = Path(self.current_file).stem if self.current_file else "project"
        self._show_file_dialog("file_dialog_project_save",
                               lambda p: self._write_project(_ensure_extension(p, ".irip")),
                               extensions=[".irip"], default_filename=default,
                               label="Save Project As", save=True)

    def _export_png(self) -> None:
        if not self.model.has_image:
            self._update_status("Nothing to export - open an image first")
            return

        def do_export(path: str) -> None:
            path = _ensure_extension(path, ".png")
            processed = self.model.get_processed_for_export()
            if processed is not None and export_png(processed, path):
                self._update_status(f"Exported: {path}")
            else:
                self._update_status("Export failed")
        default = (Path(self.current_file).stem + "_processed") if self.current_file else "output"
        self._show_file_dialog("file_dialog_export_png", do_export, extensions=[".png"],
                               default_filename=default, label="Export PNG", save=True)

    def _export_separations(self) -> None:
        if not self.model.has_image:
            self._update_status("Nothing to export - open an image first")
            return

        def do_export(path: str) -> None:
            processed = self.model.get_processed_for_export()
            channels = ["C", "M", "Y", "K", "W1", "W2", "V"]
            if processed is not None and export_separations(processed, path, channels):
                self._update_status(f"Separations exported to: {path}")
            else:
                self._update_status("Separation export failed")
        self._show_file_dialog("file_dialog_export_sep", do_export, directory=True,
                               label="Choose folder for separations")

    def _exit_app(self) -> None:
        dpg.stop_dearpygui()

    # ------------------------------------------------------------------ edit
    def _undo(self) -> None:
        self.stop_picking()
        self._snapshot_pending = False
        if self.model.filter_chain.undo():
            self._mark_dirty(rebuild_panels=True)
            self._update_status("Undo")
        else:
            self._update_status("Nothing to undo")

    def _redo(self) -> None:
        self.stop_picking()
        self._snapshot_pending = False
        if self.model.filter_chain.redo():
            self._mark_dirty(rebuild_panels=True)
            self._update_status("Redo")
        else:
            self._update_status("Nothing to redo")

    # ------------------------------------------------------------------ view
    def _fit_both(self) -> None:
        self.original_view.fit_to_window()
        self.processed_view.fit_to_window()
        if dpg.does_item_exist("zoom_combo"):
            dpg.set_value("zoom_combo", "Fit")

    def _zoom_1_to_1(self) -> None:
        self._set_zoom_preset("100%")
        if dpg.does_item_exist("zoom_combo"):
            dpg.set_value("zoom_combo", "100%")

    def _set_zoom_preset(self, preset: str) -> None:
        zoom_map = {"25%": 0.25, "50%": 0.5, "75%": 0.75, "100%": 1.0, "150%": 1.5, "200%": 2.0}
        if preset in zoom_map:
            for view in (self.original_view, self.processed_view):
                view.set_zoom(zoom_map[preset])
        elif preset == "Fit":
            self.original_view.fit_to_window()
            self.processed_view.fit_to_window()
        self._update_status()

    def _toggle_checkerboard(self, sender, app_data) -> None:
        self.original_view.set_checkerboard(app_data)
        self.processed_view.set_checkerboard(app_data)

    # ------------------------------------------------------------------ windows
    def _show_preferences(self) -> None:
        tag = "preferences_window"
        if dpg.does_item_exist(tag):
            dpg.delete_item(tag)
        vw = dpg.get_viewport_client_width()
        with dpg.window(label="Preferences", tag=tag, modal=True, no_collapse=True,
                        width=420, height=200, pos=(max(0, (vw - 420) // 2), 150),
                        on_close=lambda: dpg.delete_item(tag)):
            dpg.add_text("Preview")
            dpg.add_combo(label="Preview max size (px)", items=["512", "1024", "2048", "4096"],
                          default_value=str(getattr(self.model, "_preview_max_dim", 1024)),
                          width=120, callback=self._on_preview_size)
            dpg.add_checkbox(label="Sync zoom/pan between views", default_value=self.sync_views,
                             callback=lambda s, a: setattr(self, "sync_views", a))
            dpg.add_spacer(height=10)
            dpg.add_button(label="Close", width=80, callback=lambda: dpg.delete_item(tag))

    def _on_preview_size(self, sender, app_data) -> None:
        self.model.set_preview_max_dim(int(app_data))
        self._mark_dirty()

    def _vf13_setup_wizard(self) -> None:
        self.wizard = WorkflowWizard(self.model, on_complete=self._apply_printer_profile)
        self.wizard.show()

    def _load_printer_profile(self) -> None:
        def load(path: str) -> None:
            profile = PrinterProfile.load(path)
            if profile:
                self._apply_printer_profile(profile)
            else:
                self._update_status(f"Could not read printer profile: {Path(path).name}")
        self._show_file_dialog("file_dialog_printer_profile", load, extensions=[".json"],
                               label="Load Printer Profile")

    def _apply_printer_profile(self, profile) -> None:
        self.printer_profile = profile
        dpg.set_viewport_title(f"ImpresionRip - {profile.name}")
        self._update_status(f"Printer profile: {profile.name}")

    def _show_about(self) -> None:
        self._show_info_window("about_window", "About ImpresionRip", [
            "ImpresionRip 0.1.0",
            "Fabric printing image processor for DTF / UV-DTF.",
            "Built for the Procolored VF13 Pro Panda and compatible printers.",
            "",
            "MIT License",
        ])

    def _show_shortcuts(self) -> None:
        self._show_info_window("shortcuts_window", "Keyboard Shortcuts", [
            "Ctrl+N            New image",
            "Ctrl+O            Open image",
            "Ctrl+Shift+O      Open project",
            "Ctrl+S            Save project",
            "Ctrl+E            Export PNG",
            "Ctrl+Z / Ctrl+Y   Undo / Redo",
            "Mouse wheel       Zoom",
            "Middle drag       Pan",
            "Space + drag      Pan",
        ], width=360)

    # ------------------------------------------------------------------ shortcuts
    def _register_shortcuts(self) -> None:
        def ctrl_down() -> bool:
            keys = [getattr(dpg, n) for n in ("mvKey_LControl", "mvKey_RControl", "mvKey_Control",
                                               "mvKey_ModCtrl") if hasattr(dpg, n)]
            return any(dpg.is_key_down(k) for k in keys)

        def shift_down() -> bool:
            keys = [getattr(dpg, n) for n in ("mvKey_LShift", "mvKey_RShift", "mvKey_Shift",
                                               "mvKey_ModShift") if hasattr(dpg, n)]
            return any(dpg.is_key_down(k) for k in keys)

        def on_key(sender, key):
            if key == dpg.mvKey_Escape:
                self.stop_picking()
                return
            if not ctrl_down():
                return
            if key == dpg.mvKey_O:
                self._open_project() if shift_down() else self._open_image()
            elif key == dpg.mvKey_N:
                self._new_image()
            elif key == dpg.mvKey_S:
                self._save_project()
            elif key == dpg.mvKey_E:
                self._export_png()
            elif key == dpg.mvKey_Z:
                self._undo()
            elif key == dpg.mvKey_Y:
                self._redo()

        with dpg.handler_registry():
            dpg.add_key_press_handler(callback=on_key)

    # ------------------------------------------------------------------ status
    def _update_status(self, message: str = "") -> None:
        if not dpg.does_item_exist(self.status_bar_tag):
            return
        if message:
            dpg.set_value(self.status_bar_tag, message)
            return
        info = self.model.get_info()
        if info["has_image"]:
            profile = f"  Printer: {self.printer_profile.name}" if self.printer_profile else ""
            dpg.set_value(self.status_bar_tag,
                          f"{info['original']['width']}x{info['original']['height']}  "
                          f"Filters: {info['filter_count']}  "
                          f"Zoom: {self.original_view.state.zoom:.0%}{profile}")
        else:
            dpg.set_value(self.status_bar_tag, "Ready - Open an image to start")


def main():
    """Main entry point."""
    dpg.create_context()
    app = MainWindow()
    app.create_ui()

    while dpg.is_dearpygui_running():
        app.tick()
        app.original_view.render()
        app.processed_view.render()
        dpg.render_dearpygui_frame()

    dpg.destroy_context()


if __name__ == "__main__":
    main()
