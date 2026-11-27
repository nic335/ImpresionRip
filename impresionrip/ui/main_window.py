"""Main window and application UI."""

from __future__ import annotations
import dearpygui.dearpygui as dpg
import numpy as np
import os
from typing import Optional, Callable, List, Dict, Any
from pathlib import Path

from impresionrip.core import (ImageModel, Project, create_project_from_image, 
                  export_png, export_separations, export_project_package,
                  get_builtin_profiles, VF13_PRO_PANDA)
from impresionrip.core.filters import (ColorTransparencyFilter, HalftoneFilter, WhiteInkFilter,
                          SharpeningFilter, NoiseReductionFilter, InkLimitingFilter)
from impresionrip.ui.image_view import ImageView
from impresionrip.ui.controls import create_filter_panel
from impresionrip.utils.image_utils import load_image, image_to_base64


class MainWindow:
    """Main application window."""
    
    def __init__(self):
        self.model = ImageModel()
        self.project: Optional[Project] = None
        self.current_file: Optional[str] = None
        
        # UI components
        self.original_view: Optional[ImageView] = None
        self.processed_view: Optional[ImageView] = None
        self.filter_panels: List = []
        
        # State
        self.sync_views: bool = True
        self.eyedropper_active: bool = False
        self.eyedropper_target_filter: int = -1
        
        # DPG tags
        self.primary_window_tag = "primary_window"
        self.status_bar_tag = "status_bar"
        self.filter_list_tag = "filter_list"
        
    def create_ui(self) -> None:
        """Create the complete UI."""
        # Viewport
        dpg.create_viewport(title="ImpresionRip - Fabric Printing Processor",
                          width=1400, height=900, resizable=True)
        
        # Theme
        self._setup_theme()
        
        # Main window
        with dpg.window(label="ImpresionRip", tag=self.primary_window_tag,
                       no_close=True, no_collapse=True, no_move=True,
                       no_resize=True, no_title_bar=True,
                       menubar=True) as main_window:
            
            # Menu bar
            self._create_menu_bar()
            
            # Toolbar
            self._create_toolbar()
            
            # Main content area - horizontal split
            with dpg.group(horizontal=True):
                # Left: Original view
                with dpg.child_window(label="Original", width=650, height=-1, 
                                    border=True, menubar=False):
                    self.original_view = ImageView(
                        "Original View", width=630, height=550,
                        on_zoom_change=self._on_zoom_change,
                        on_pan_change=self._on_pan_change,
                        on_pixel_hover=self._on_pixel_hover_original,
                        on_file_drop=self._on_file_drop
                    )
                    self.original_view.create_ui(dpg.last_item())
                
                # Right: Processed view + controls
                with dpg.child_window(label="Processed & Controls", width=-1, height=-1,
                                    border=True, menubar=False):
                    # Processed view
                    with dpg.child_window(label="Processed View", width=-1, height=550,
                                        border=True, menubar=False):
                        self.processed_view = ImageView(
                            "Processed View", width=630, height=530,
                            on_zoom_change=self._on_zoom_change,
                            on_pan_change=self._on_pan_change,
                            on_pixel_hover=self._on_pixel_hover_processed,
                            on_file_drop=self._on_file_drop
                        )
                        self.processed_view.create_ui(dpg.last_item())
                    
                    # Controls
                    with dpg.child_window(label="Filter Controls", width=-1, height=-1,
                                        border=True, menubar=False):
                        self._create_filter_controls()
            
            # Status bar
            with dpg.viewport_menu_bar():
                pass  # Status bar at bottom
            
            # Status text at bottom
            dpg.add_text("Ready", tag=self.status_bar_tag, parent=self.primary_window_tag)
        
        # Register model callback
        self.model.register_callback(self._on_model_change)
        
        # Setup viewport
        dpg.setup_dearpygui()
        dpg.show_viewport()
        dpg.set_primary_window(self.primary_window_tag, True)
    
    def _setup_theme(self) -> None:
        """Setup dark professional theme."""
        with dpg.theme() as global_theme:
            with dpg.theme_component(dpg.mvAll):
                dpg.add_theme_color(dpg.mvThemeCol_WindowBg, (30, 30, 35), category=dpg.mvThemeCat_Core)
                dpg.add_theme_color(dpg.mvThemeCol_ChildBg, (35, 35, 40), category=dpg.mvThemeCat_Core)
                dpg.add_theme_color(dpg.mvThemeCol_FrameBg, (45, 45, 50), category=dpg.mvThemeCat_Core)
                dpg.add_theme_color(dpg.mvThemeCol_FrameBgHovered, (55, 55, 60), category=dpg.mvThemeCat_Core)
                dpg.add_theme_color(dpg.mvThemeCol_FrameBgActive, (65, 65, 70), category=dpg.mvThemeCat_Core)
                dpg.add_theme_color(dpg.mvThemeCol_Button, (60, 60, 70), category=dpg.mvThemeCat_Core)
                dpg.add_theme_color(dpg.mvThemeCol_ButtonHovered, (80, 80, 90), category=dpg.mvThemeCat_Core)
                dpg.add_theme_color(dpg.mvThemeCol_ButtonActive, (100, 100, 110), category=dpg.mvThemeCat_Core)
                dpg.add_theme_color(dpg.mvThemeCol_Header, (50, 50, 60), category=dpg.mvThemeCat_Core)
                dpg.add_theme_color(dpg.mvThemeCol_HeaderHovered, (70, 70, 80), category=dpg.mvThemeCat_Core)
                dpg.add_theme_color(dpg.mvThemeCol_HeaderActive, (90, 90, 100), category=dpg.mvThemeCat_Core)
                dpg.add_theme_color(dpg.mvThemeCol_Text, (220, 220, 220), category=dpg.mvThemeCat_Core)
                dpg.add_theme_style(dpg.mvStyleVar_FrameRounding, 4, category=dpg.mvThemeCat_Core)
                dpg.add_theme_style(dpg.mvStyleVar_WindowRounding, 4, category=dpg.mvThemeCat_Core)
                dpg.add_theme_style(dpg.mvStyleVar_ChildRounding, 4, category=dpg.mvThemeCat_Core)
        
        dpg.bind_theme(global_theme)
    
    def _create_menu_bar(self) -> None:
        """Create application menu bar."""
        with dpg.menu_bar(parent=self.primary_window_tag):
            # File menu
            with dpg.menu(label="File"):
                dpg.add_menu_item(label="New Image\tCtrl+N", callback=self._new_image)
                dpg.add_menu_item(label="Open Image\tCtrl+O", callback=self._open_image)
                dpg.add_separator()
                dpg.add_menu_item(label="Open Project\tCtrl+Shift+O", callback=self._open_project)
                dpg.add_menu_item(label="Save Project\tCtrl+S", callback=self._save_project)
                dpg.add_menu_item(label="Save Project As...", callback=self._save_project_as)
                dpg.add_separator()
                dpg.add_menu_item(label="Export PNG\tCtrl+E", callback=self._export_png)
                dpg.add_menu_item(label="Export Separations...", callback=self._export_separations)
                dpg.add_separator()
                dpg.add_menu_item(label="Recent Files", callback=lambda: None)  # Submenu placeholder
                dpg.add_separator()
                dpg.add_menu_item(label="Exit", callback=self._exit_app)
            
            # Edit menu
            with dpg.menu(label="Edit"):
                dpg.add_menu_item(label="Undo\tCtrl+Z", callback=self._undo)
                dpg.add_menu_item(label="Redo\tCtrl+Y", callback=self._redo)
                dpg.add_separator()
                dpg.add_menu_item(label="Preferences", callback=self._show_preferences)
            
            # View menu
            with dpg.menu(label="View"):
                dpg.add_menu_item(label="Fit Original", callback=lambda: self.original_view.fit_to_window())
                dpg.add_menu_item(label="Fit Processed", callback=lambda: self.processed_view.fit_to_window())
                dpg.add_menu_item(label="1:1 Zoom", callback=self._zoom_1_to_1)
                dpg.add_separator()
                dpg.add_checkbox(label="Sync Views", default_value=True, 
                               callback=lambda s, a: setattr(self, 'sync_views', a))
                dpg.add_checkbox(label="Checkerboard", default_value=True,
                               callback=self._toggle_checkerboard)
            
            # Filters menu
            with dpg.menu(label="Filters"):
                dpg.add_menu_item(label="Add Color Transparency", 
                                callback=lambda: self._add_filter(ColorTransparencyFilter))
                dpg.add_menu_item(label="Add Halftone/Screening", 
                                callback=lambda: self._add_filter(HalftoneFilter))
                dpg.add_menu_item(label="Add White Ink Underbase", 
                                callback=lambda: self._add_filter(WhiteInkFilter))
                dpg.add_menu_item(label="Add Sharpening", 
                                callback=lambda: self._add_filter(SharpeningFilter))
                dpg.add_menu_item(label="Add Noise Reduction", 
                                callback=lambda: self._add_filter(NoiseReductionFilter))
                dpg.add_menu_item(label="Add Ink Limiting", 
                                callback=lambda: self._add_filter(InkLimitingFilter))
            
            # Printer menu
            with dpg.menu(label="Printer"):
                dpg.add_menu_item(label="VF13 Pro Panda Setup", callback=self._vf13_setup_wizard)
                dpg.add_menu_item(label="Load Printer Profile...", callback=self._load_printer_profile)
                dpg.add_separator()
                for profile_id, profile in get_builtin_profiles().items():
                    dpg.add_menu_item(label=profile.name, callback=lambda s, a, p=profile: self._apply_printer_profile(p))
            
            # Help menu
            with dpg.menu(label="Help"):
                dpg.add_menu_item(label="About", callback=self._show_about)
                dpg.add_menu_item(label="Keyboard Shortcuts", callback=self._show_shortcuts)
    
    def _create_toolbar(self) -> None:
        """Create toolbar."""
        with dpg.group(horizontal=True, parent=self.primary_window_tag):
            dpg.add_button(label="Open", callback=self._open_image, small=True)
            dpg.add_button(label="Save", callback=self._save_project, small=True)
            dpg.add_button(label="Export PNG", callback=self._export_png, small=True)
            dpg.add_separator()
            dpg.add_button(label="Undo", callback=self._undo, small=True)
            dpg.add_button(label="Redo", callback=self._redo, small=True)
            dpg.add_separator()
            dpg.add_button(label="Fit", callback=lambda: [self.original_view.fit_to_window(), self.processed_view.fit_to_window()], small=True)
            dpg.add_button(label="1:1", callback=self._zoom_1_to_1, small=True)
            dpg.add_separator()
            dpg.add_text("Zoom:")
            dpg.add_combo(items=["25%", "50%", "75%", "100%", "150%", "200%", "Fit"], 
                         default_value="Fit", width=80,
                         callback=lambda s, a: self._set_zoom_preset(a))
    
    def _create_filter_controls(self) -> None:
        """Create filter control panel area."""
        # Add filter button
        with dpg.group(horizontal=True):
            dpg.add_button(label="+ Add Filter", callback=self._show_add_filter_menu)
            dpg.add_text("Filters:", color=(180, 180, 180))
        
        dpg.add_separator()
        
        # Filter list container
        with dpg.child_window(tag=self.filter_list_tag, height=-1, border=False):
            pass  # Panels added dynamically
        
        self._refresh_filter_panels()
    
    def _refresh_filter_panels(self) -> None:
        """Rebuild filter panels from model."""
        # Clear existing
        if dpg.does_item_exist(self.filter_list_tag):
            dpg.delete_item(self.filter_list_tag, children_only=True)
        
        self.filter_panels.clear()
        
        for i, filter_obj in enumerate(self.model.filter_chain.get_all_filters()):
            panel = create_filter_panel(
                filter_obj, i,
                on_param_change=self._on_filter_param_change,
                on_enable_change=self._on_filter_enable_change,
                on_remove=self._on_filter_remove
            )
            panel.create_ui(self.filter_list_tag)
            self.filter_panels.append(panel)
    
    # Event handlers
    def _on_model_change(self, event: str) -> None:
        """Handle model changes."""
        if event in ("processed_changed", "preview_changed", "filter_changed", "filter_param_changed"):
            self._update_views()
            self._update_status()
        elif event == "filter_added":
            self._refresh_filter_panels()
        elif event == "filter_removed":
            self._refresh_filter_panels()
    
    def _update_views(self) -> None:
        """Update both image views."""
        # Update original view
        if self.model.preview_original is not None:
            self.original_view.set_image(self.model.preview_original)
        
        # Update processed view
        if self.model.preview_processed is not None:
            self.processed_view.set_image(self.model.preview_processed)
        
        # Render
        self.original_view.render()
        self.processed_view.render()
    
    def _on_zoom_change(self, zoom: float) -> None:
        """Sync zoom between views."""
        if self.sync_views and self.original_view and self.processed_view:
            # Determine which view triggered the change
            # For simplicity, sync both ways
            pass
    
    def _on_pan_change(self, pan_x: float, pan_y: float) -> None:
        """Sync pan between views."""
        if self.sync_views and self.original_view and self.processed_view:
            pass
    
    def _on_pixel_hover_original(self, x: int, y: int, pixel: tuple) -> None:
        """Handle pixel hover on original."""
        r, g, b, a = pixel
        dpg.set_value(self.status_bar_tag, 
                     f"Original: ({x}, {y})  RGB=({r:.3f}, {g:.3f}, {b:.3f})  A={a:.3f}")
        
        # If eyedropper active, add color
        if self.eyedropper_active and self.eyedropper_target_filter >= 0:
            filter_obj = self.model.filter_chain.get_filter(self.eyedropper_target_filter)
            if isinstance(filter_obj, ColorTransparencyFilter):
                filter_obj.add_target((r, g, b), 0.1, 0.0)
                self._refresh_filter_panels()
                self.eyedropper_active = False
                self.original_view.set_eyedropper_mode(False)
                self.processed_view.set_eyedropper_mode(False)
    
    def _on_pixel_hover_processed(self, x: int, y: int, pixel: tuple) -> None:
        """Handle pixel hover on processed."""
        r, g, b, a = pixel
        dpg.set_value(self.status_bar_tag, 
                     f"Processed: ({x}, {y})  RGB=({r:.3f}, {g:.3f}, {b:.3f})  A={a:.3f}")
    
    def _on_filter_param_change(self, index: int, param: str, value: Any) -> None:
        self.model.update_filter_param(index, param, value)
    
    def _on_filter_enable_change(self, index: int, enabled: bool) -> None:
        self.model.set_filter_enabled(index, enabled)
    
    def _on_filter_remove(self, index: int) -> None:
        self.model.remove_filter(index)
    
    def _add_filter(self, filter_class) -> None:
        """Add a new filter of given class."""
        filter_obj = filter_class()
        self.model.add_filter(filter_obj)
    
    def _show_add_filter_menu(self) -> None:
        """Show popup menu for adding filters."""
        # Could implement a popup menu here
        pass
    
    def _refresh_filter_panels(self) -> None:
        """Rebuild filter panels."""
        if dpg.does_item_exist(self.filter_list_tag):
            dpg.delete_item(self.filter_list_tag, children_only=True)
        
        self.filter_panels.clear()
        
        for i, filter_obj in enumerate(self.model.filter_chain.get_all_filters()):
            panel = create_filter_panel(
                filter_obj, i,
                on_param_change=self._on_filter_param_change,
                on_enable_change=self._on_filter_enable_change,
                on_remove=self._on_filter_remove
            )
            panel.create_ui(self.filter_list_tag)
            self.filter_panels.append(panel)
    
    # Menu callbacks
    def _new_image(self) -> None:
        self.model.clear()
        self.current_file = None
        self.project = None
    
    def _on_file_drop(self, path: str) -> None:
        """Handle file dropped onto image view."""
        if self.model.load_from_file(path):
            self.current_file = path
            self._update_status(f"Loaded: {Path(path).name}")
    
    def _create_image_file_dialog(self, tag: str, callback) -> None:
        """Create a file dialog for images with proper extensions."""
        dpg.file_dialog(directory_selector=False, show=False,
                       width=800, height=500,
                       default_path=os.path.expanduser("~"),
                       callback=callback, tag=tag)
        # Add image file extensions after dialog is created (next frame)
        def add_exts():
            dpg.add_file_extension(".png", parent=tag, color=(255, 255, 255, 255), custom_text="PNG Image")
            dpg.add_file_extension(".jpg", parent=tag, color=(255, 255, 255, 255), custom_text="JPEG Image")
            dpg.add_file_extension(".jpeg", parent=tag, color=(255, 255, 255, 255), custom_text="JPEG Image")
            dpg.add_file_extension(".tif", parent=tag, color=(255, 255, 255, 255), custom_text="TIFF Image")
            dpg.add_file_extension(".tiff", parent=tag, color=(255, 255, 255, 255), custom_text="TIFF Image")
            dpg.add_file_extension(".bmp", parent=tag, color=(255, 255, 255, 255), custom_text="BMP Image")
            dpg.add_file_extension(".webp", parent=tag, color=(255, 255, 255, 255), custom_text="WebP Image")
            dpg.configure_item(tag, show=True)
        dpg.set_frame_callback(1, add_exts)

    def _create_project_file_dialog(self, tag: str, callback, save: bool = False) -> None:
        """Create a file dialog for projects (.irip)."""
        dpg.file_dialog(directory_selector=False, show=False,
                       width=800, height=500,
                       default_path=os.path.expanduser("~"),
                       callback=callback, tag=tag)
        if save:
            dpg.set_value(tag, "project.irip")  # default filename
        # Add extension after dialog is created (next frame)
        def add_exts():
            dpg.add_file_extension(".irip", parent=tag, color=(255, 200, 100, 255), custom_text="ImpresionRip Project")
            dpg.configure_item(tag, show=True)
        dpg.set_frame_callback(1, add_exts)

    def _open_image(self) -> None:
        self._create_image_file_dialog("file_dialog_open", self._file_dialog_callback)
    
    def _file_dialog_callback(self, sender, app_data) -> None:
        if "file_path_name" in app_data:
            path = app_data["file_path_name"]
            if self.model.load_from_file(path):
                self.current_file = path
                self._update_status(f"Loaded: {Path(path).name}")
    
    def _open_project(self) -> None:
        self._create_project_file_dialog("file_dialog_project_open", self._project_dialog_callback)
    
    def _project_dialog_callback(self, sender, app_data) -> None:
        if "file_path_name" in app_data:
            path = app_data["file_path_name"]
            project = Project.load(path)
            if project and project.apply_to_model(self.model):
                self.project = project
                self.current_file = path
                self._update_status(f"Loaded project: {Path(path).name}")
    
    def _save_project(self) -> None:
        if self.project and self.current_file:
            self.project = Project.from_model(self.model, Path(self.current_file).name)
            self.project.save(self.current_file)
            self._update_status("Project saved")
        else:
            self._save_project_as()
    
    def _save_project_as(self) -> None:
        self._create_project_file_dialog("file_dialog_project_save", self._save_project_dialog_callback, save=True)
    
    def _save_project_dialog_callback(self, sender, app_data) -> None:
        if "file_path_name" in app_data:
            path = app_data["file_path_name"]
            self.project = Project.from_model(self.model, Path(path).name)
            if self.project.save(path):
                self.current_file = path
                self._update_status(f"Project saved: {Path(path).name}")
    
    def _export_png(self) -> None:
        self._create_image_file_dialog("file_dialog_export_png", self._export_png_callback)
        # Set default filename for export
        dpg.set_value("file_dialog_export_png", "output.png")
    
    def _export_png_callback(self, sender, app_data) -> None:
        if "file_path_name" in app_data:
            path = app_data["file_path_name"]
            processed = self.model.get_processed_for_export()
            if processed is not None and export_png(processed, path):
                self._update_status(f"Exported: {Path(path).name}")
    
    def _export_separations(self) -> None:
        with dpg.file_dialog(directory_selector=True, show=True,
                           width=800, height=500,
                           default_path=os.path.expanduser("~"),
                           callback=self._export_separations_callback,
                           tag="file_dialog_export_sep"):
            pass
    
    def _export_separations_callback(self, sender, app_data) -> None:
        if "file_path_name" in app_data:
            path = app_data["file_path_name"]
            processed = self.model.get_processed_for_export()
            if processed is not None:
                channels = ["C", "M", "Y", "K", "W1", "W2", "V"]
                if export_separations(processed, path, channels):
                    self._update_status(f"Separations exported to: {path}")
    
    def _exit_app(self) -> None:
        dpg.stop_dearpygui()
    
    def _undo(self) -> None:
        if self.model.filter_chain.undo():
            self._refresh_filter_panels()
            self._update_status("Undo")
    
    def _redo(self) -> None:
        if self.model.filter_chain.redo():
            self._refresh_filter_panels()
            self._update_status("Redo")
    
    def _zoom_1_to_1(self) -> None:
        if self.original_view:
            self.original_view.set_zoom(1.0)
        if self.processed_view:
            self.processed_view.set_zoom(1.0)
    
    def _set_zoom_preset(self, preset: str) -> None:
        zoom_map = {"25%": 0.25, "50%": 0.5, "75%": 0.75, "100%": 1.0, 
                    "150%": 1.5, "200%": 2.0}
        if preset in zoom_map:
            zoom = zoom_map[preset]
            if self.original_view:
                self.original_view.set_zoom(zoom)
            if self.processed_view:
                self.processed_view.set_zoom(zoom)
        elif preset == "Fit":
            if self.original_view:
                self.original_view.fit_to_window()
            if self.processed_view:
                self.processed_view.fit_to_window()
    
    def _toggle_checkerboard(self, sender, app_data) -> None:
        # Toggle checkerboard background
        pass
    
    def _show_preferences(self) -> None:
        pass
    
    def _vf13_setup_wizard(self) -> None:
        # Launch workflow wizard
        pass
    
    def _load_printer_profile(self) -> None:
        pass
    
    def _apply_printer_profile(self, profile) -> None:
        self._update_status(f"Applied printer profile: {profile.name}")
    
    def _show_about(self) -> None:
        pass
    
    def _show_shortcuts(self) -> None:
        pass
    
    def _update_status(self, message: str = "") -> None:
        if message:
            dpg.set_value(self.status_bar_tag, message)
        else:
            info = self.model.get_info()
            if info["has_image"]:
                dpg.set_value(self.status_bar_tag, 
                             f"{info['original']['width']}x{info['original']['height']}  "
                             f"Filters: {info['filter_count']}  "
                             f"Zoom: {self.original_view.state.zoom:.0%}")
            else:
                dpg.set_value(self.status_bar_tag, "Ready - Open an image to start")


def main():
    """Main entry point."""
    dpg.create_context()
    
    app = MainWindow()
    app.create_ui()
    
    # Main loop
    while dpg.is_dearpygui_running():
        # Update textures
        if app.original_view:
            app.original_view.update_texture()
        if app.processed_view:
            app.processed_view.update_texture()
        
        # Render views
        if app.original_view:
            app.original_view.render()
        if app.processed_view:
            app.processed_view.render()
        
        dpg.render_dearpygui_frame()
    
    dpg.destroy_context()


if __name__ == "__main__":
    main()