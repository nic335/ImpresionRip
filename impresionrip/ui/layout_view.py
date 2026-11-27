"""Layout/Nesting view for gang runs."""

from __future__ import annotations
import dearpygui.dearpygui as dpg
import numpy as np
from typing import Optional, List, Callable

from impresionrip.core import LayoutEngine, LayoutItem, SheetConfig, NestingPattern
from impresionrip.ui.image_view import ImageView


class LayoutView:
    """Layout and nesting view."""
    
    def __init__(self, model, on_add_item: Callable[[], None]):
        self.model = model
        self.on_add_item = on_add_item
        self.layout_engine: Optional[LayoutEngine] = None
        self.preview_view: Optional[ImageView] = None
        self.window_tag = "layout_window"
        self.items: List[LayoutItem] = []
        self.config = SheetConfig()
    
    def create_ui(self, parent: int) -> int:
        """Create layout view UI."""
        with dpg.child_window(label="Layout & Nesting", tag=self.window_tag,
                             parent=parent, border=True):
            # Toolbar
            with dpg.group(horizontal=True):
                dpg.add_button(label="+ Add Design", callback=self.on_add_item, small=True)
                dpg.add_button(label="Auto Nest", callback=self._auto_nest, small=True)
                dpg.add_button(label="Clear", callback=self._clear_layout, small=True)
                dpg.add_separator()
                dpg.add_text("Pattern:")
                dpg.add_combo(items=[p.value for p in NestingPattern],
                             default_value=NestingPattern.GRID.value,
                             width=120, callback=self._on_pattern_change,
                             tag="layout_pattern")
            
            dpg.add_separator()
            
            # Settings
            with dpg.collapsing_header(label="Sheet Settings", default_open=True):
                with dpg.group(horizontal=True):
                    dpg.add_input_float(label="Width (mm)", default_value=self.config.width_mm,
                                      min_value=50, max_value=2000, width=150,
                                      callback=lambda s, a: setattr(self.config, 'width_mm', a),
                                      tag="sheet_width")
                    dpg.add_input_float(label="Height (mm, 0=roll)", default_value=self.config.height_mm,
                                      min_value=0, max_value=3000, width=150,
                                      callback=lambda s, a: setattr(self.config, 'height_mm', a),
                                      tag="sheet_height")
                
                with dpg.group(horizontal=True):
                    dpg.add_input_float(label="Margin (mm)", default_value=self.config.margin_mm,
                                      min_value=0, max_value=50, width=150,
                                      callback=lambda s, a: setattr(self.config, 'margin_mm', a),
                                      tag="sheet_margin")
                    dpg.add_input_float(label="Gutter (mm)", default_value=self.config.gutter_mm,
                                      min_value=0, max_value=50, width=150,
                                      callback=lambda s, a: setattr(self.config, 'gutter_mm', a),
                                      tag="sheet_gutter")
                    dpg.add_input_float(label="Bleed (mm)", default_value=self.config.bleed_mm,
                                      min_value=0, max_value=20, width=150,
                                      callback=lambda s, a: setattr(self.config, 'bleed_mm', a),
                                      tag="sheet_bleed")
                
                with dpg.group(horizontal=True):
                    dpg.add_checkbox(label="Registration Marks", default_value=self.config.registration_marks,
                                   callback=lambda s, a: setattr(self.config, 'registration_marks', a))
                    dpg.add_checkbox(label="Color Bars", default_value=self.config.color_bars,
                                   callback=lambda s, a: setattr(self.config, 'color_bars', a))
            
            dpg.add_separator()
            
            # Preview
            with dpg.child_window(label="Layout Preview", height=400, border=True):
                self.preview_view = ImageView("Layout Preview", width=800, height=380)
                self.preview_view.create_ui(dpg.last_item())
            
            dpg.add_separator()
            
            # Report
            with dpg.collapsing_header(label="Nesting Report", default_open=False):
                dpg.add_text("Report will appear after nesting", tag="layout_report", wrap=780)
        
        return self.window_tag
    
    def add_item(self, image: np.ndarray, name: str, width_mm: float, height_mm: float) -> None:
        """Add item to layout."""
        item = LayoutItem(
            image=image,
            name=name,
            width_mm=width_mm,
            height_mm=height_mm,
            quantity=1
        )
        self.items.append(item)
        self._update_preview()
    
    def _auto_nest(self) -> None:
        """Run auto-nesting."""
        if not self.items:
            return
        
        self.layout_engine = LayoutEngine(self.config)
        pattern = NestingPattern(dpg.get_value("layout_pattern"))
        self.layout_engine.nest_items(self.items, pattern)
        
        self._update_preview()
        self._update_report()
    
    def _clear_layout(self) -> None:
        """Clear all items."""
        self.items.clear()
        self.layout_engine = None
        if self.preview_view:
            self.preview_view.set_image(np.zeros((400, 600, 4), dtype=np.float32))
        dpg.set_value("layout_report", "Layout cleared")
    
    def _on_pattern_change(self, sender, app_data) -> None:
        """Handle pattern change."""
        if self.layout_engine:
            self._auto_nest()
    
    def _update_preview(self) -> None:
        """Update layout preview."""
        if self.layout_engine and self.preview_view:
            preview = self.layout_engine.generate_preview(dpi=150)
            self.preview_view.set_image(preview)
            self.preview_view.fit_to_window()
    
    def _update_report(self) -> None:
        """Update nesting report."""
        if self.layout_engine:
            report = self.layout_engine.get_report()
            text = (f"Sheets Used: {report['sheets_used']}\n"
                   f"Total Items: {report['total_items']}\n"
                   f"Material Utilization: {report['utilization_percent']:.1f}%\n"
                   f"Total Area: {report['total_area_mm2']:.0f} mm²\n\n"
                   f"Items:\n")
            for item in report['items']:
                text += f"  {item['name']}: ({item['x_mm']:.1f}, {item['y_mm']:.1f}) mm, "
                text += f"rot={item['rotation']}°, sheet={item['sheet']}\n"
            dpg.set_value("layout_report", text)