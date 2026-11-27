"""Filter control panels for Dear PyGui."""

from __future__ import annotations
import dearpygui.dearpygui as dpg
from typing import Dict, Any, Callable, Optional, List
from dataclasses import dataclass

from impresionrip.core.filters import (Filter, ColorTransparencyFilter, HalftoneFilter, 
                          WhiteInkFilter, SharpeningFilter, NoiseReductionFilter,
                          InkLimitingFilter, LinearizationFilter,
                          HalftonePattern, ScreeningAlgorithm, HalftoneLayer)


@dataclass
class FilterUIState:
    """UI state for a filter panel."""
    expanded: bool = True
    filter_index: int = -1


class FilterControlPanel:
    """Base class for filter control panels."""
    
    def __init__(self, filter_obj: Filter, index: int, 
                 on_param_change: Callable[[int, str, Any], None],
                 on_enable_change: Callable[[int, bool], None],
                 on_remove: Callable[[int], None]):
        self.filter = filter_obj
        self.index = index
        self.on_param_change = on_param_change
        self.on_enable_change = on_enable_change
        self.on_remove = on_remove
        self.state = FilterUIState(filter_index=index)
        self.widget_tags: Dict[str, int] = {}
    
    def create_ui(self, parent: int) -> int:
        """Create the filter panel UI."""
        with dpg.collapsing_header(label=self.filter.DISPLAY_NAME, 
                                   default_open=self.state.expanded,
                                   tag=f"filter_{self.index}_header",
                                   parent=parent) as header:
            # Enable checkbox
            dpg.add_checkbox(label="Enabled", default_value=self.filter.enabled,
                           callback=self._on_enable_change,
                           tag=f"filter_{self.index}_enabled",
                           parent=header)
            
            # Remove button
            dpg.add_button(label="Remove", callback=self._on_remove,
                          tag=f"filter_{self.index}_remove",
                          parent=header, small=True)
            
            # Reset button
            dpg.add_button(label="Reset", callback=self._on_reset,
                          tag=f"filter_{self.index}_reset",
                          parent=header, small=True)
            
            # Parameters
            self._create_parameters(header)
        
        return header
    
    def _create_parameters(self, parent: int) -> None:
        """Create parameter widgets based on filter PARAMETERS."""
        for param in self.filter.PARAMETERS:
            self._create_param_widget(parent, param)
    
    def _create_param_widget(self, parent: int, param) -> None:
        """Create a single parameter widget."""
        tag = f"filter_{self.index}_{param.name}"
        value = self.filter.get_param(param.name, param.default)
        
        if param.param_type == "float":
            dpg.add_slider_float(label=param.label, default_value=value,
                               min_value=param.min_value or 0.0,
                               max_value=param.max_value or 1.0,
                               format="%.3f",
                               callback=self._make_param_callback(param.name),
                               tag=tag, parent=parent)
        elif param.param_type == "int":
            dpg.add_slider_int(label=param.label, default_value=value,
                             min_value=int(param.min_value or 0),
                             max_value=int(param.max_value or 100),
                             callback=self._make_param_callback(param.name),
                             tag=tag, parent=parent)
        elif param.param_type == "bool":
            dpg.add_checkbox(label=param.label, default_value=value,
                           callback=self._make_param_callback(param.name),
                           tag=tag, parent=parent)
        elif param.param_type == "choice":
            dpg.add_combo(label=param.label, default_value=value,
                        items=param.choices or [],
                        callback=self._make_param_callback(param.name),
                        tag=tag, parent=parent)
        elif param.param_type == "color":
            dpg.add_color_edit(label=param.label, default_value=value,
                             callback=self._make_param_callback(param.name),
                             tag=tag, parent=parent, alpha_bar=True)
        elif param.param_type == "curve":
            # Simplified - would need custom curve editor
            dpg.add_text(f"{param.label}: Curve editor (TBD)", parent=parent)
        elif param.param_type == "json":
            # Hidden/internal parameter
            pass
        
        self.widget_tags[param.name] = tag
    
    def _make_param_callback(self, param_name: str) -> Callable:
        def callback(sender, app_data):
            self.on_param_change(self.index, param_name, app_data)
        return callback
    
    def _on_enable_change(self, sender, app_data) -> None:
        self.on_enable_change(self.index, app_data)
    
    def _on_remove(self, sender, app_data) -> None:
        self.on_remove(self.index)
    
    def _on_reset(self, sender, app_data) -> None:
        self.filter.reset_to_defaults()
        self._update_widgets()
    
    def _update_widgets(self) -> None:
        """Update widget values from filter params."""
        for param in self.filter.PARAMETERS:
            if param.name in self.widget_tags:
                tag = self.widget_tags[param.name]
                value = self.filter.get_param(param.name, param.default)
                try:
                    dpg.set_value(tag, value)
                except:
                    pass
    
    def update_filter(self, filter_obj: Filter) -> None:
        """Update with new filter instance."""
        self.filter = filter_obj
        self._update_widgets()


class ColorTransparencyPanel(FilterControlPanel):
    """Specialized panel for Color Transparency filter."""
    
    def _create_parameters(self, parent: int) -> None:
        # Custom UI for color targets
        with dpg.group(parent=parent, tag=f"filter_{self.index}_ct_group"):
            # Preview mode
            dpg.add_combo(label="Preview", 
                         items=["Result", "Alpha Mask", "Original"],
                         default_value=self.filter.get_param("preview_mode", "result").capitalize(),
                         callback=lambda s, a: self.on_param_change(self.index, "preview_mode", a.lower()),
                         parent=parent)
            
            dpg.add_checkbox(label="Invert Mask",
                           default_value=self.filter.get_param("invert_mask", False),
                           callback=lambda s, a: self.on_param_change(self.index, "invert_mask", a),
                           parent=parent)
            
            dpg.add_slider_float(label="Global Feather",
                               default_value=self.filter.get_param("global_feather", 0.0),
                               min_value=0.0, max_value=0.5,
                               callback=lambda s, a: self.on_param_change(self.index, "global_feather", a),
                               parent=parent)
            
            dpg.add_separator(parent=parent)
            
            # Color targets list
            dpg.add_text("Target Colors:", parent=parent)
            
            with dpg.group(horizontal=True, parent=parent):
                dpg.add_button(label="+ Add Color", callback=self._add_color_target,
                              small=True, parent=parent)
                dpg.add_button(label="Eyedropper", callback=self._activate_eyedropper,
                              small=True, parent=parent)
            
            # Color target entries
            self._render_color_targets(parent)
    
    def _render_color_targets(self, parent: int) -> None:
        """Render list of color targets."""
        # Clear existing
        if dpg.does_item_exist(f"filter_{self.index}_targets"):
            dpg.delete_item(f"filter_{self.index}_targets", children_only=True)
        
        with dpg.group(tag=f"filter_{self.index}_targets", parent=parent):
            for i, target in enumerate(self.filter.get_targets()):
                with dpg.group(horizontal=True, parent=f"filter_{self.index}_targets"):
                    # Color swatch
                    r, g, b = [int(c * 255) for c in target.color]
                    dpg.add_color_button(tag=f"filter_{self.index}_color_{i}",
                                       default_value=(r, g, b, 255),
                                       no_picker=True, width=30, height=20)
                    
                    # Tolerance
                    dpg.add_slider_float(label=f"Tol {i}", default_value=target.tolerance,
                                       min_value=0.0, max_value=1.0, width=100,
                                       callback=lambda s, a, idx=i: self._update_target(idx, "tolerance", a))
                    
                    # Feather
                    dpg.add_slider_float(label=f"Feather {i}", default_value=target.feather,
                                       min_value=0.0, max_value=0.5, width=100,
                                       callback=lambda s, a, idx=i: self._update_target(idx, "feather", a))
                    
                    # Enabled
                    dpg.add_checkbox(label="", default_value=target.enabled,
                                   callback=lambda s, a, idx=i: self._update_target(idx, "enabled", a))
                    
                    # Remove
                    dpg.add_button(label="X", callback=lambda s, a, idx=i: self._remove_target(idx),
                                 small=True)
    
    def _add_color_target(self, sender, app_data) -> None:
        # Add a default color (red)
        self.filter.add_target((1.0, 0.0, 0.0), 0.1, 0.0)
        self._render_color_targets(dpg.get_item_parent(f"filter_{self.index}_targets"))
    
    def _remove_target(self, index: int) -> None:
        self.filter.remove_target(index)
        self._render_color_targets(dpg.get_item_parent(f"filter_{self.index}_targets"))
    
    def _update_target(self, index: int, attr: str, value: Any) -> None:
        self.filter.update_target(index, **{attr: value})
    
    def _activate_eyedropper(self, sender, app_data) -> None:
        # Signal to main window to activate eyedropper
        pass


class HalftonePanel(FilterControlPanel):
    """Specialized panel for Halftone filter."""
    
    def _create_parameters(self, parent: int) -> None:
        # Global controls
        with dpg.group(parent=parent):
            dpg.add_slider_float(label="Global Angle", default_value=self.filter.get_param("global_angle", 45),
                               min_value=0, max_value=360,
                               callback=lambda s, a: self.on_param_change(self.index, "global_angle", a),
                               parent=parent)
            dpg.add_slider_float(label="Global Size", default_value=self.filter.get_param("global_size", 4),
                               min_value=0.5, max_value=50,
                               callback=lambda s, a: self.on_param_change(self.index, "global_size", a),
                               parent=parent)
            dpg.add_slider_float(label="Ink Limit %", default_value=self.filter.get_param("ink_limit", 100),
                               min_value=0, max_value=100,
                               callback=lambda s, a: self.on_param_change(self.index, "ink_limit", a),
                               parent=parent)
            dpg.add_checkbox(label="Anti-aliasing", default_value=self.filter.get_param("anti_alias", True),
                           callback=lambda s, a: self.on_param_change(self.index, "anti_alias", a),
                           parent=parent)
            dpg.add_checkbox(label="Preserve Highlights", default_value=self.filter.get_param("preserve_highlights", True),
                           callback=lambda s, a: self.on_param_change(self.index, "preserve_highlights", a),
                           parent=parent)
        
        dpg.add_separator(parent=parent)
        
        # Layers
        dpg.add_text("Halftone Layers:", parent=parent)
        
        with dpg.group(horizontal=True, parent=parent):
            dpg.add_button(label="+ Add Layer", callback=self._add_layer, small=True, parent=parent)
            dpg.add_button(label="CMYK Preset", callback=self._add_cmyk_preset, small=True, parent=parent)
        
        # Layer list
        self._render_layers(parent)
    
    def _render_layers(self, parent: int) -> None:
        if dpg.does_item_exist(f"filter_{self.index}_layers"):
            dpg.delete_item(f"filter_{self.index}_layers", children_only=True)
        
        with dpg.group(tag=f"filter_{self.index}_layers", parent=parent):
            for i, layer in enumerate(self.filter.get_layers()):
                with dpg.collapsing_header(label=f"Layer {i+1}: {layer.pattern.value} ({layer.channel})",
                                         default_open=True, parent=f"filter_{self.index}_layers"):
                    self._create_layer_controls(i, layer, f"filter_{self.index}_layers")
    
    def _create_layer_controls(self, layer_idx: int, layer: HalftoneLayer, parent: int) -> None:
        # Pattern
        patterns = [p.value for p in HalftonePattern]
        dpg.add_combo(label="Pattern", default_value=layer.pattern.value,
                     items=patterns,
                     callback=lambda s, a, idx=layer_idx: self._update_layer(idx, "pattern", a),
                     parent=parent)
        
        # Algorithm
        algorithms = [a.value for a in ScreeningAlgorithm]
        dpg.add_combo(label="Algorithm", default_value=layer.algorithm.value,
                     items=algorithms,
                     callback=lambda s, a, idx=layer_idx: self._update_layer(idx, "algorithm", a),
                     parent=parent)
        
        # Channel
        channels = ["C", "M", "Y", "K", "W", "all"]
        dpg.add_combo(label="Channel", default_value=layer.channel,
                     items=channels,
                     callback=lambda s, a, idx=layer_idx: self._update_layer(idx, "channel", a),
                     parent=parent)
        
        # Angle
        dpg.add_slider_float(label="Angle", default_value=layer.angle,
                           min_value=0, max_value=360,
                           callback=lambda s, a, idx=layer_idx: self._update_layer(idx, "angle", a),
                           parent=parent)
        
        # Size
        dpg.add_slider_float(label="Size (px)", default_value=layer.size,
                           min_value=0.5, max_value=50,
                           callback=lambda s, a, idx=layer_idx: self._update_layer(idx, "size", a),
                           parent=parent)
        
        # Frequency
        dpg.add_slider_float(label="Frequency (LPI)", default_value=layer.frequency,
                           min_value=10, max_value=300,
                           callback=lambda s, a, idx=layer_idx: self._update_layer(idx, "frequency", a),
                           parent=parent)
        
        # Enabled
        dpg.add_checkbox(label="Enabled", default_value=layer.enabled,
                       callback=lambda s, a, idx=layer_idx: self._update_layer(idx, "enabled", a),
                       parent=parent)
        
        # Remove
        dpg.add_button(label="Remove Layer", 
                      callback=lambda s, a, idx=layer_idx: self._remove_layer(idx),
                      small=True, parent=parent)
    
    def _add_layer(self, sender, app_data) -> None:
        self.filter.add_layer(HalftoneLayer())
        self._render_layers(dpg.get_item_parent(f"filter_{self.index}_layers"))
    
    def _add_cmyk_preset(self, sender, app_data) -> None:
        cmyk_layers = [
            HalftoneLayer(pattern=HalftonePattern.ROUND_DOTS, algorithm=ScreeningAlgorithm.AM,
                         angle=45, size=4, frequency=85, channel="K"),
            HalftoneLayer(pattern=HalftonePattern.ROUND_DOTS, algorithm=ScreeningAlgorithm.AM,
                         angle=15, size=4, frequency=85, channel="C"),
            HalftoneLayer(pattern=HalftonePattern.ROUND_DOTS, algorithm=ScreeningAlgorithm.AM,
                         angle=75, size=4, frequency=85, channel="M"),
            HalftoneLayer(pattern=HalftonePattern.ROUND_DOTS, algorithm=ScreeningAlgorithm.AM,
                         angle=0, size=4, frequency=85, channel="Y"),
        ]
        self.filter._layers.clear()
        for layer in cmyk_layers:
            self.filter.add_layer(layer)
        self._render_layers(dpg.get_item_parent(f"filter_{self.index}_layers"))
    
    def _remove_layer(self, index: int) -> None:
        self.filter.remove_layer(index)
        self._render_layers(dpg.get_item_parent(f"filter_{self.index}_layers"))
    
    def _update_layer(self, index: int, attr: str, value: Any) -> None:
        layer = self.filter.get_layers()[index]
        setattr(layer, attr, value if attr != "pattern" else HalftonePattern(value))
        self.filter._update_layers_json()


class WhiteInkPanel(FilterControlPanel):
    """Specialized panel for White Ink filter."""
    
    def _create_parameters(self, parent: int) -> None:
        # W1 Channel
        with dpg.collapsing_header(label="White Channel 1 (W1)", default_open=True, parent=parent):
            dpg.add_checkbox(label="Enabled", default_value=self.filter.get_param("w1_enabled", True),
                           callback=lambda s, a: self.on_param_change(self.index, "w1_enabled", a),
                           parent=parent)
            dpg.add_combo(label="Mode", items=["invaginate", "extend", "normal"],
                         default_value=self.filter.get_param("w1_mode", "invaginate"),
                         callback=lambda s, a: self.on_param_change(self.index, "w1_mode", a),
                         parent=parent)
            dpg.add_slider_float(label="Choke (mm)", default_value=self.filter.get_param("w1_choke_mm", 0.2),
                               min_value=0, max_value=5,
                               callback=lambda s, a: self.on_param_change(self.index, "w1_choke_mm", a),
                               parent=parent)
            dpg.add_slider_float(label="Spread (mm)", default_value=self.filter.get_param("w1_spread_mm", 0),
                               min_value=0, max_value=5,
                               callback=lambda s, a: self.on_param_change(self.index, "w1_spread_mm", a),
                               parent=parent)
        
        # W2 Channel
        with dpg.collapsing_header(label="White Channel 2 (W2)", default_open=True, parent=parent):
            dpg.add_checkbox(label="Enabled", default_value=self.filter.get_param("w2_enabled", True),
                           callback=lambda s, a: self.on_param_change(self.index, "w2_enabled", a),
                           parent=parent)
            dpg.add_combo(label="Mode", items=["invaginate", "extend", "normal"],
                         default_value=self.filter.get_param("w2_mode", "extend"),
                         callback=lambda s, a: self.on_param_change(self.index, "w2_mode", a),
                         parent=parent)
            dpg.add_slider_float(label="Choke (mm)", default_value=self.filter.get_param("w2_choke_mm", 0),
                               min_value=0, max_value=5,
                               callback=lambda s, a: self.on_param_change(self.index, "w2_choke_mm", a),
                               parent=parent)
            dpg.add_slider_float(label="Spread (mm)", default_value=self.filter.get_param("w2_spread_mm", 0.2),
                               min_value=0, max_value=5,
                               callback=lambda s, a: self.on_param_change(self.index, "w2_spread_mm", a),
                               parent=parent)
        
        # Common settings
        dpg.add_separator(parent=parent)
        dpg.add_slider_float(label="Min White Threshold", default_value=self.filter.get_param("min_threshold", 0.05),
                           min_value=0, max_value=0.5,
                           callback=lambda s, a: self.on_param_change(self.index, "min_threshold", a),
                           parent=parent)
        dpg.add_text("Density Curve (edit in curve editor)", parent=parent)
        
        # Preview mode
        dpg.add_combo(label="Preview Mode", items=["Composite", "White Only", "Channels", "Fabric Sim"],
                     default_value=self.filter.get_param("preview_mode", "composite").capitalize(),
                     callback=lambda s, a: self.on_param_change(self.index, "preview_mode", a.lower()),
                     parent=parent)
        
        # Fabric color for simulation
        with dpg.group(horizontal=True, parent=parent):
            dpg.add_color_edit(label="Fabric Color", 
                             default_value=(25, 25, 25, 255),
                             alpha_bar=False, parent=parent,
                             callback=lambda s, a: self.on_param_change(self.index, "fabric_color", a))


def create_filter_panel(filter_obj: Filter, index: int,
                       on_param_change: Callable,
                       on_enable_change: Callable,
                       on_remove: Callable) -> FilterControlPanel:
    """Factory to create appropriate panel for filter type."""
    if isinstance(filter_obj, ColorTransparencyFilter):
        return ColorTransparencyPanel(filter_obj, index, on_param_change, on_enable_change, on_remove)
    elif isinstance(filter_obj, HalftoneFilter):
        return HalftonePanel(filter_obj, index, on_param_change, on_enable_change, on_remove)
    elif isinstance(filter_obj, WhiteInkFilter):
        return WhiteInkPanel(filter_obj, index, on_param_change, on_enable_change, on_remove)
    else:
        return FilterControlPanel(filter_obj, index, on_param_change, on_enable_change, on_remove)