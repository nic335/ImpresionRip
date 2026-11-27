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
    
    def show(self) -> None:
        """Show the wizard window."""
        if dpg.does_item_exist(self.window_tag):
            dpg.delete_item(self.window_tag)
        
        with dpg.window(label="Printer Setup Wizard", tag=self.window_tag,
                       modal=True, width=700, height=550,
                       no_close=True, no_collapse=True):
            # Progress indicator
            with dpg.group(horizontal=True, tag="wizard_progress"):
                for i, (name, desc) in enumerate(self.steps):
                    color = (100, 200, 100) if i <= self.current_step else (100, 100, 100)
                    dpg.add_text(f"  {i+1}. {name}  ", color=color)
                    if i < len(self.steps) - 1:
                        dpg.add_text(" → ", color=(80, 80, 80))
            
            dpg.add_separator()
            
            # Step content
            with dpg.child_window(tag="wizard_content", height=-80, border=False):
                self._render_step()
            
            dpg.add_separator()
            
            # Navigation buttons
            with dpg.group(horizontal=True):
                dpg.add_button(label="Back", callback=self._on_back, 
                              enabled=self.current_step > 0, tag="wizard_back")
                dpg.add_button(label="Cancel", callback=self._on_cancel)
                dpg.add_button(label="Next", callback=self._on_next, 
                              tag="wizard_next")
                dpg.add_button(label="Finish", callback=self._on_finish, 
                              show=False, tag="wizard_finish")
    
    def _render_step(self) -> None:
        """Render current step content."""
        dpg.delete_item("wizard_content", children_only=True)
        
        if self.current_step == 0:
            self._step_printer()
        elif self.current_step == 1:
            self._step_icc()
        elif self.current_step == 2:
            self._step_white_ink()
        elif self.current_step == 3:
            self._step_resolution()
        elif self.current_step == 4:
            self._step_review()
    
    def _step_printer(self) -> None:
        """Step 1: Select printer."""
        dpg.add_text("Select Your Printer", parent="wizard_content")
        dpg.add_text("Choose the printer model you're using:", parent="wizard_content")
        dpg.add_separator(parent="wizard_content")
        
        profiles = get_builtin_profiles()
        for profile_id, profile in profiles.items():
            with dpg.group(horizontal=True, parent="wizard_content"):
                selected = (profile_id == "vf13_pro_panda")
                dpg.add_checkbox(label="", default_value=selected, 
                               callback=lambda s, a, p=profile: setattr(self, 'selected_profile', p),
                               parent="wizard_content")
                with dpg.group(parent="wizard_content"):
                    dpg.add_text(profile.name)
                    dpg.add_text(f"  {profile.manufacturer} {profile.model} - {profile.print_width_mm}mm wide", 
                               color=(180, 180, 180))
                    if profile.notes:
                        dpg.add_text(f"  {profile.notes}", color=(150, 150, 150))
    
    def _step_icc(self) -> None:
        """Step 2: ICC Profile."""
        dpg.add_text("Color Profile (ICC)", parent="wizard_content")
        dpg.add_text("Load an ICC profile for your printer/ink/fabric combination:", parent="wizard_content")
        dpg.add_separator(parent="wizard_content")
        
        with dpg.group(horizontal=True, parent="wizard_content"):
            dpg.add_input_text(label="Profile Path", default_value=self.icc_profile_path,
                             width=400, readonly=True, tag="icc_path_input")
            dpg.add_button(label="Browse...", callback=self._browse_icc, parent="wizard_content")
        
        dpg.add_text("If you don't have a custom profile, you can use the built-in sRGB profile.", 
                    color=(180, 180, 180), parent="wizard_content", wrap=650)
    
    def _step_white_ink(self) -> None:
        """Step 3: White Ink Configuration."""
        dpg.add_text("White Ink Underbase", parent="wizard_content")
        dpg.add_text("Configure white ink choke/spread for your printer:", parent="wizard_content")
        dpg.add_separator(parent="wizard_content")
        
        # VF13 Pro defaults
        defaults = self.selected_profile.white_ink_defaults
        
        dpg.add_text("W1 (First White Channel):", parent="wizard_content")
        with dpg.group(horizontal=True, parent="wizard_content"):
            dpg.add_combo(label="Mode", items=["invaginate", "extend", "normal"],
                         default_value=defaults.get("w1_mode", "invaginate"),
                         tag="w1_mode", width=150, parent="wizard_content")
            dpg.add_slider_float(label="Choke (mm)", default_value=defaults.get("w1_choke_mm", 0.2),
                               min_value=0, max_value=5, tag="w1_choke", parent="wizard_content")
            dpg.add_slider_float(label="Spread (mm)", default_value=defaults.get("w1_spread_mm", 0),
                               min_value=0, max_value=5, tag="w1_spread", parent="wizard_content")
        
        dpg.add_text("W2 (Second White Channel):", parent="wizard_content")
        with dpg.group(horizontal=True, parent="wizard_content"):
            dpg.add_combo(label="Mode", items=["invaginate", "extend", "normal"],
                         default_value=defaults.get("w2_mode", "extend"),
                         tag="w2_mode", width=150, parent="wizard_content")
            dpg.add_slider_float(label="Choke (mm)", default_value=defaults.get("w2_choke_mm", 0),
                               min_value=0, max_value=5, tag="w2_choke", parent="wizard_content")
            dpg.add_slider_float(label="Spread (mm)", default_value=defaults.get("w2_spread_mm", 0.2),
                               min_value=0, max_value=5, tag="w2_spread", parent="wizard_content")
        
        dpg.add_text("Note: VF13 Pro uses W1=invaginate (choke) 0.20mm, W2=extend (spread) 0.20mm", 
                    color=(255, 200, 100), parent="wizard_content", wrap=650)
    
    def _step_resolution(self) -> None:
        """Step 4: Resolution."""
        dpg.add_text("Print Resolution", parent="wizard_content")
        dpg.add_text("Choose between quality and speed:", parent="wizard_content")
        dpg.add_separator(parent="wizard_content")
        
        for res in self.selected_profile.resolutions:
            with dpg.group(horizontal=True, parent="wizard_content"):
                is_default = (res == self.selected_profile.resolutions[0])
                dpg.add_checkbox(label="", default_value=is_default,
                               callback=lambda s, a, r=res: setattr(self, 'selected_resolution', r),
                               parent="wizard_content")
                with dpg.group(parent="wizard_content"):
                    dpg.add_text(f"{res['name']}: {res['dpi_x']}x{res['dpi_y']} DPI, {res['passes']}-pass")
    
    def _step_review(self) -> None:
        """Step 5: Review settings."""
        dpg.add_text("Review Settings", parent="wizard_content")
        dpg.add_separator(parent="wizard_content")
        
        dpg.add_text(f"Printer: {self.selected_profile.name}", parent="wizard_content")
        dpg.add_text(f"Resolution: {self.selected_resolution['name']} ({self.selected_resolution['dpi_x']}x{self.selected_resolution['dpi_y']})", 
                    parent="wizard_content")
        dpg.add_text(f"ICC Profile: {self.icc_profile_path or 'Built-in sRGB'}", parent="wizard_content")
        
        dpg.add_separator(parent="wizard_content")
        dpg.add_text("White Ink:", parent="wizard_content")
        w1_mode = dpg.get_value("w1_mode") if dpg.does_item_exist("w1_mode") else "invaginate"
        w1_choke = dpg.get_value("w1_choke") if dpg.does_item_exist("w1_choke") else 0.2
        w2_mode = dpg.get_value("w2_mode") if dpg.does_item_exist("w2_mode") else "extend"
        w2_spread = dpg.get_value("w2_spread") if dpg.does_item_exist("w2_spread") else 0.2
        dpg.add_text(f"  W1: {w1_mode} choke={w1_choke}mm", parent="wizard_content")
        dpg.add_text(f"  W2: {w2_mode} spread={w2_spread}mm", parent="wizard_content")
        
        dpg.add_separator(parent="wizard_content")
        dpg.add_text("Click Finish to apply settings and add white ink filter to your workflow.", 
                    color=(100, 200, 100), parent="wizard_content", wrap=650)
    
    def _browse_icc(self) -> None:
        with dpg.file_dialog(
            directory_selector=False, show=True,
            callback=lambda s, a: self._on_icc_selected(a.get("file_path_name", "")),
            tag="icc_browse_dialog",
            width=600, height=400
        ):
            pass
    
    def _on_icc_selected(self, path: str) -> None:
        if path:
            self.icc_profile_path = path
            if dpg.does_item_exist("icc_path_input"):
                dpg.set_value("icc_path_input", path)
    
    def _on_back(self) -> None:
        self.current_step = max(0, self.current_step - 1)
        self._update_ui()
    
    def _on_next(self) -> None:
        if self.current_step < len(self.steps) - 1:
            self.current_step += 1
            self._update_ui()
    
    def _on_cancel(self) -> None:
        if dpg.does_item_exist(self.window_tag):
            dpg.delete_item(self.window_tag)
    
    def _on_finish(self) -> None:
        # Apply settings
        self._apply_settings()
        
        if dpg.does_item_exist(self.window_tag):
            dpg.delete_item(self.window_tag)
        
        if self.on_complete:
            self.on_complete(self.selected_profile)
    
    def _update_ui(self) -> None:
        """Update wizard UI for current step."""
        # Update progress
        for i, (name, desc) in enumerate(self.steps):
            if dpg.does_item_exist(f"wizard_progress"):
                # Re-render progress
                pass
        
        # Update buttons
        dpg.configure_item("wizard_back", enabled=self.current_step > 0)
        dpg.configure_item("wizard_next", show=self.current_step < len(self.steps) - 1)
        dpg.configure_item("wizard_finish", show=self.current_step == len(self.steps) - 1)
        
        self._render_step()
    
    def _apply_settings(self) -> None:
        """Apply wizard settings to model."""
        # Add white ink filter with configured settings
        white_filter = WhiteInkFilter(
            enabled=True,
            w1_enabled=True,
            w1_mode=dpg.get_value("w1_mode") if dpg.does_item_exist("w1_mode") else "invaginate",
            w1_choke_mm=dpg.get_value("w1_choke") if dpg.does_item_exist("w1_choke") else 0.2,
            w1_spread_mm=dpg.get_value("w1_spread") if dpg.does_item_exist("w1_spread") else 0,
            w2_enabled=True,
            w2_mode=dpg.get_value("w2_mode") if dpg.does_item_exist("w2_mode") else "extend",
            w2_choke_mm=dpg.get_value("w2_choke") if dpg.does_item_exist("w2_choke") else 0,
            w2_spread_mm=dpg.get_value("w2_spread") if dpg.does_item_exist("w2_spread") else 0.2,
        )
        self.model.add_filter(white_filter)
        
        # Store printer profile info in project
        if self.model.project:
            self.model.project.printer_profile = self.selected_profile.name