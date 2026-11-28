"""Project file dialogs and workflow wizard."""

from __future__ import annotations
import dearpygui.dearpygui as dpg
from typing import Optional, Callable, List, Dict, Any
from pathlib import Path

from impresionrip.core import (Project, create_project_from_image, get_builtin_profiles, VF13_PRO_PANDA)
from impresionrip.core.filters import WhiteInkFilter


class ProjectDialog:
    """Project file open/save dialogs."""
    
    @staticmethod
    def show_open_dialog(callback: Callable[[str], None]) -> None:
        """Show open project dialog."""
        with dpg.file_dialog(
            directory_selector=False, show=True,
            callback=lambda s, a: callback(a.get("file_path_name", "")) if a.get("file_path_name") else None,
            tag="project_open_dialog",
            width=600, height=400
        ):
            pass
    
    @staticmethod
    def show_save_dialog(callback: Callable[[str], None], default_name: str = "project.irip") -> None:
        """Show save project dialog."""
        with dpg.file_dialog(
            directory_selector=False, show=True,
            default_filename=default_name,
            callback=lambda s, a: callback(a.get("file_path_name", "")) if a.get("file_path_name") else None,
            tag="project_save_dialog",
            width=600, height=400
        ):
            pass


class ImageDialog:
    """Image file open dialog."""
    
    @staticmethod
    def show_open_dialog(callback: Callable[[str], None]) -> None:
        """Show open image dialog."""
        with dpg.file_dialog(
            directory_selector=False, show=True,
            callback=lambda s, a: callback(a.get("file_path_name", "")) if a.get("file_path_name") else None,
            tag="image_open_dialog",
            width=600, height=400
        ):
            pass


class ExportDialog:
    """Export dialogs."""
    
    @staticmethod
    def show_png_dialog(callback: Callable[[str], None], default_name: str = "output.png") -> None:
        """Show export PNG dialog."""
        with dpg.file_dialog(
            directory_selector=False, show=True,
            default_filename=default_name,
            callback=lambda s, a: callback(a.get("file_path_name", "")) if a.get("file_path_name") else None,
            tag="export_png_dialog",
            width=600, height=400
        ):
            pass
    
    @staticmethod
    def show_separations_dialog(callback: Callable[[str], None]) -> None:
        """Show export separations directory dialog."""
        with dpg.file_dialog(
            directory_selector=True, show=True,
            callback=lambda s, a: callback(a.get("file_path_name", "")) if a.get("file_path_name") else None,
            tag="export_sep_dialog",
            width=600, height=400
        ):
            pass


class WorkflowWizard:
    """Step-by-step workflow wizard for printer setup."""

    def __init__(self, model, on_complete: Optional[Callable] = None):
        self.model = model
        self.on_complete = on_complete
        self.current_step = 0
        self.profiles = get_builtin_profiles()
        self.selected_profile = VF13_PRO_PANDA
        self.selected_resolution = VF13_PRO_PANDA.resolutions[0]
        self.icc_profile_path = ""
        self.window_tag = "wizard_window"
        self.steps = [
            ("Printer", "Select your printer model"),
            ("ICC Profile", "Load color profile for accurate colors"),
            ("White Ink", "Configure white underbase (choke/spread)"),
            ("Resolution", "Choose print quality vs speed"),
            ("Review", "Review settings and start processing"),
        ]
        self._load_white_defaults()

    def _load_white_defaults(self) -> None:
        d = self.selected_profile.white_ink_defaults
        self.white = {
            "w1_mode": d.get("w1_mode", "invaginate"),
            "w1_choke_mm": float(d.get("w1_choke_mm", 0.2)),
            "w1_spread_mm": float(d.get("w1_spread_mm", 0.0)),
            "w2_mode": d.get("w2_mode", "extend"),
            "w2_choke_mm": float(d.get("w2_choke_mm", 0.0)),
            "w2_spread_mm": float(d.get("w2_spread_mm", 0.2)),
        }

    def show(self) -> None:
        """Show the wizard window."""
        if dpg.does_item_exist(self.window_tag):
            dpg.delete_item(self.window_tag)

        vw, vh = dpg.get_viewport_client_width(), dpg.get_viewport_client_height()
        with dpg.window(label="Printer Setup Wizard", tag=self.window_tag,
                        modal=True, width=720, height=520,
                        pos=(max(0, (vw - 720) // 2), max(0, (vh - 520) // 2)),
                        no_collapse=True, on_close=self._on_cancel):
            dpg.add_group(horizontal=True, tag="wizard_progress")
            dpg.add_separator()
            dpg.add_child_window(tag="wizard_content", height=-40, border=False)
            dpg.add_separator()
            with dpg.group(horizontal=True):
                dpg.add_button(label="Back", callback=self._on_back, tag="wizard_back")
                dpg.add_button(label="Cancel", callback=self._on_cancel)
                dpg.add_button(label="Next", callback=self._on_next, tag="wizard_next")
                dpg.add_button(label="Finish", callback=self._on_finish, tag="wizard_finish")
        self._update_ui()

    # ---- steps -------------------------------------------------------------
    def _render_progress(self) -> None:
        dpg.delete_item("wizard_progress", children_only=True)
        for i, (name, _desc) in enumerate(self.steps):
            color = (100, 200, 100) if i <= self.current_step else (110, 110, 110)
            dpg.add_text(f"{i+1}. {name}", color=color, parent="wizard_progress")
            if i < len(self.steps) - 1:
                dpg.add_text(">", color=(80, 80, 80), parent="wizard_progress")

    def _render_step(self) -> None:
        dpg.delete_item("wizard_content", children_only=True)
        [self._step_printer, self._step_icc, self._step_white_ink,
         self._step_resolution, self._step_review][self.current_step]()

    def _step_printer(self) -> None:
        c = "wizard_content"
        dpg.add_text("Select Your Printer", parent=c)
        dpg.add_separator(parent=c)
        names = [p.name for p in self.profiles.values()]
        dpg.add_radio_button(items=names, default_value=self.selected_profile.name,
                             callback=self._on_printer_selected, parent=c)
        dpg.add_spacer(height=8, parent=c)
        p = self.selected_profile
        dpg.add_text(f"{p.manufacturer} {p.model} - {p.print_width_mm}mm wide",
                     color=(180, 180, 180), parent=c)
        if p.notes:
            dpg.add_text(p.notes, color=(150, 150, 150), wrap=660, parent=c)

    def _on_printer_selected(self, sender, app_data) -> None:
        for p in self.profiles.values():
            if p.name == app_data:
                self.selected_profile = p
                if p.resolutions:
                    self.selected_resolution = p.resolutions[0]
                self._load_white_defaults()
        self._render_step()

    def _step_icc(self) -> None:
        c = "wizard_content"
        dpg.add_text("Color Profile (ICC)", parent=c)
        dpg.add_text("Load an ICC profile for your printer/ink/fabric combination:", parent=c)
        dpg.add_separator(parent=c)
        with dpg.group(horizontal=True, parent=c):
            dpg.add_input_text(label="Profile", default_value=self.icc_profile_path,
                               width=420, readonly=True, tag="icc_path_input")
            dpg.add_button(label="Browse...", callback=self._browse_icc)
            dpg.add_button(label="Clear", callback=lambda: self._on_icc_selected("", clear=True))
        dpg.add_text("Without a custom profile, the built-in sRGB profile is used.",
                     color=(180, 180, 180), parent=c, wrap=660)

    def _step_white_ink(self) -> None:
        c = "wizard_content"
        dpg.add_text("White Ink Underbase", parent=c)
        dpg.add_separator(parent=c)
        for ch, title in (("w1", "W1 (First White Channel)"), ("w2", "W2 (Second White Channel)")):
            dpg.add_text(f"{title}:", parent=c)
            dpg.add_combo(label=f"Mode##{ch}", items=["invaginate", "extend", "normal"],
                          default_value=self.white[f"{ch}_mode"], width=150, parent=c,
                          callback=lambda s, a, k=f"{ch}_mode": self.white.__setitem__(k, a))
            dpg.add_slider_float(label=f"Choke (mm)##{ch}", default_value=self.white[f"{ch}_choke_mm"],
                                 min_value=0, max_value=5, width=300, parent=c,
                                 callback=lambda s, a, k=f"{ch}_choke_mm": self.white.__setitem__(k, a))
            dpg.add_slider_float(label=f"Spread (mm)##{ch}", default_value=self.white[f"{ch}_spread_mm"],
                                 min_value=0, max_value=5, width=300, parent=c,
                                 callback=lambda s, a, k=f"{ch}_spread_mm": self.white.__setitem__(k, a))
            dpg.add_spacer(height=6, parent=c)
        dpg.add_text("Note: VF13 Pro uses W1=invaginate (choke) 0.20mm, W2=extend (spread) 0.20mm",
                     color=(255, 200, 100), parent=c, wrap=660)

    def _step_resolution(self) -> None:
        c = "wizard_content"
        dpg.add_text("Print Resolution", parent=c)
        dpg.add_text("Choose between quality and speed:", parent=c)
        dpg.add_separator(parent=c)
        labels = [self._res_label(r) for r in self.selected_profile.resolutions]
        dpg.add_radio_button(items=labels, default_value=self._res_label(self.selected_resolution),
                             callback=self._on_resolution_selected, parent=c)

    @staticmethod
    def _res_label(res: Dict[str, Any]) -> str:
        return f"{res['name']}: {res['dpi_x']}x{res['dpi_y']} DPI, {res['passes']}-pass"

    def _on_resolution_selected(self, sender, app_data) -> None:
        for r in self.selected_profile.resolutions:
            if self._res_label(r) == app_data:
                self.selected_resolution = r

    def _step_review(self) -> None:
        c = "wizard_content"
        r = self.selected_resolution
        w = self.white
        dpg.add_text("Review Settings", parent=c)
        dpg.add_separator(parent=c)
        dpg.add_text(f"Printer: {self.selected_profile.name}", parent=c)
        dpg.add_text(f"Resolution: {r['name']} ({r['dpi_x']}x{r['dpi_y']})", parent=c)
        dpg.add_text(f"ICC Profile: {self.icc_profile_path or 'Built-in sRGB'}", parent=c)
        dpg.add_separator(parent=c)
        dpg.add_text("White Ink:", parent=c)
        dpg.add_text(f"  W1: {w['w1_mode']}  choke={w['w1_choke_mm']:.2f}mm  spread={w['w1_spread_mm']:.2f}mm", parent=c)
        dpg.add_text(f"  W2: {w['w2_mode']}  choke={w['w2_choke_mm']:.2f}mm  spread={w['w2_spread_mm']:.2f}mm", parent=c)
        dpg.add_separator(parent=c)
        dpg.add_text("Click Finish to add a White Ink filter with these settings.",
                     color=(100, 200, 100), parent=c, wrap=660)

    # ---- ICC browse ----------------------------------------------------------
    def _browse_icc(self) -> None:
        tag = "icc_browse_dialog"
        if dpg.does_item_exist(tag):
            dpg.delete_item(tag)
        with dpg.file_dialog(directory_selector=False, show=True, modal=True,
                             width=760, height=460, tag=tag,
                             callback=lambda s, a: self._on_icc_selected(a.get("file_path_name", ""))):
            dpg.add_file_extension("ICC profiles (*.icc *.icm){.icc,.icm}", color=(150, 255, 150, 255))
            dpg.add_file_extension(".*")

    def _on_icc_selected(self, path: str, clear: bool = False) -> None:
        if path or clear:
            self.icc_profile_path = path
            if dpg.does_item_exist("icc_path_input"):
                dpg.set_value("icc_path_input", path)

    # ---- navigation ----------------------------------------------------------
    def _on_back(self) -> None:
        self.current_step = max(0, self.current_step - 1)
        self._update_ui()

    def _on_next(self) -> None:
        if self.current_step < len(self.steps) - 1:
            self.current_step += 1
            self._update_ui()

    def _on_cancel(self, *args) -> None:
        if dpg.does_item_exist(self.window_tag):
            dpg.delete_item(self.window_tag)

    def _on_finish(self) -> None:
        self._apply_settings()
        self._on_cancel()
        if self.on_complete:
            self.on_complete(self.selected_profile)

    def _update_ui(self) -> None:
        last = len(self.steps) - 1
        dpg.configure_item("wizard_back", enabled=self.current_step > 0)
        dpg.configure_item("wizard_next", show=self.current_step < last)
        dpg.configure_item("wizard_finish", show=self.current_step == last)
        self._render_progress()
        self._render_step()

    def _apply_settings(self) -> None:
        """Apply wizard settings to model."""
        w = self.white
        white_filter = WhiteInkFilter(
            w1_enabled=True, w1_mode=w["w1_mode"],
            w1_choke_mm=w["w1_choke_mm"], w1_spread_mm=w["w1_spread_mm"],
            w2_enabled=True, w2_mode=w["w2_mode"],
            w2_choke_mm=w["w2_choke_mm"], w2_spread_mm=w["w2_spread_mm"],
        )
        self.model.add_filter(white_filter)
        if self.icc_profile_path:
            try:
                from impresionrip.core import color_manager
                color_manager.load_profile(self.icc_profile_path)
            except Exception as e:
                print(f"Could not load ICC profile: {e}")
