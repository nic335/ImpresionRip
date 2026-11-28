"""Dear PyGui image view components with pan/zoom."""

from __future__ import annotations
import dearpygui.dearpygui as dpg
import numpy as np
from typing import Optional, Callable, Tuple
from dataclasses import dataclass


@dataclass
class ViewState:
    """View state for pan/zoom."""
    zoom: float = 1.0
    pan_x: float = 0.0
    pan_y: float = 0.0
    width: int = 0
    height: int = 0
    image_width: int = 0
    image_height: int = 0


class ImageView:
    """DPG-based image view with pan/zoom and synchronization."""
    
    def __init__(self, label: str, width: int = 600, height: int = 400,
                 on_zoom_change: Optional[Callable[[float], None]] = None,
                 on_pan_change: Optional[Callable[[float, float], None]] = None,
                 on_pixel_hover: Optional[Callable[[int, int, Tuple[float, float, float, float]], None]] = None,
                 on_file_drop: Optional[Callable[[str], None]] = None):
        self.label = label
        self.width = width
        self.height = height
        self.on_zoom_change = on_zoom_change
        self.on_pan_change = on_pan_change
        self.on_pixel_hover = on_pixel_hover
        self.on_file_drop = on_file_drop
        
        self.state = ViewState()
        self.texture_tag: Optional[int] = None
        self.image_tag: Optional[int] = None
        self.window_tag: Optional[int] = None
        self.canvas_tag: Optional[int] = None
        self._texture_data: Optional[np.ndarray] = None
        self._dirty: bool = False
        self._eyedropper_mode: bool = False
        self._show_checkerboard: bool = True
        
        # Checkerboard texture for transparency
        self._checkerboard_tag: Optional[int] = None
        self._tex_w: int = 1
        self._tex_h: int = 1
        self.on_pixel_click: Optional[Callable[[int, int, Tuple[float, float, float, float]], None]] = None
        self.on_right_click: Optional[Callable[[], None]] = None
        self._drag_origin: Optional[Tuple[float, float]] = None

    def create_ui(self, parent: int) -> int:
        """Create the DPG UI elements inside the parent container."""
        # Use the parent container directly (it's already a child_window from main_window)
        self.window_tag = parent
        
        # Create checkerboard texture
        self._create_checkerboard()
        
        # Create placeholder texture for initial image (1x1 transparent)
        with dpg.texture_registry(show=False):
            self.texture_tag = dpg.add_raw_texture(
                1, 1, [0.0, 0.0, 0.0, 0.0], format=dpg.mvFormat_Float_rgba
            )
        
        # Drawlist for rendering
        with dpg.drawlist(width=self.width, height=self.height, 
                          tag=f"{self.label}_drawlist", parent=parent) as drawlist_tag:
            self.canvas_tag = drawlist_tag
            
            # Background checkerboard
            if self._checkerboard_tag:
                dpg.draw_image(self._checkerboard_tag, (0, 0), (self.width, self.height),
                               tag=f"{self.label}_bg", parent=drawlist_tag)
            
            # Image (will be updated)
            self.image_tag = dpg.draw_image(self.texture_tag, (0, 0), (0, 0), 
                                            tag=f"{self.label}_img", parent=drawlist_tag)
        
        # Register drop callback for drag-and-drop on the parent container
        if self.on_file_drop:
            dpg.set_item_drop_callback(parent, self._on_file_drop)
        
        # Register handlers
        self._register_handlers()
        
        return parent
    
    def _create_checkerboard(self) -> None:
        """Create a checkerboard texture exactly the size of the view (square tiles)."""
        w, h, square = int(self.width), int(self.height), 16
        yy, xx = np.mgrid[:h, :w]
        light = ((xx // square + yy // square) % 2 == 0)[:, :, None]
        board = np.where(light, np.float32(0.85), np.float32(0.55)).repeat(4, axis=2)
        board[:, :, 3] = 1.0
        old = self._checkerboard_tag
        with dpg.texture_registry(show=False):
            self._checkerboard_tag = dpg.add_raw_texture(
                w, h, board.astype(np.float32).ravel(), format=dpg.mvFormat_Float_rgba)
        if dpg.does_item_exist(f"{self.label}_bg"):
            dpg.configure_item(f"{self.label}_bg", texture_tag=self._checkerboard_tag,
                               pmax=(w, h))
        if old is not None and dpg.does_item_exist(old):
            dpg.delete_item(old)
    
    def _register_handlers(self) -> None:
        """Register mouse/keyboard handlers."""
        with dpg.handler_registry():
            # Mouse wheel for zoom
            dpg.add_mouse_wheel_handler(callback=self._on_mouse_wheel)
            # Mouse drag for pan
            dpg.add_mouse_drag_handler(button=dpg.mvMouseButton_Middle, 
                                       callback=self._on_mouse_drag)
            dpg.add_mouse_drag_handler(button=dpg.mvMouseButton_Left, 
                                       callback=self._on_left_drag)
            # Hover for pixel info
            dpg.add_mouse_move_handler(callback=self._on_mouse_move)
            # Click for eyedropper / pixel pick
            dpg.add_mouse_click_handler(button=dpg.mvMouseButton_Left,
                                        callback=self._on_mouse_click)
            dpg.add_mouse_click_handler(button=dpg.mvMouseButton_Right,
                                        callback=self._on_right_click)
            # Start/end of drags (drag deltas are cumulative since drag start)
            dpg.add_mouse_down_handler(button=dpg.mvMouseButton_Middle, callback=self._on_drag_start)
            dpg.add_mouse_down_handler(button=dpg.mvMouseButton_Left, callback=self._on_drag_start)
            dpg.add_mouse_release_handler(callback=self._on_drag_end)

    def _pixel_under_mouse(self):
        """Return (x, y, pixel) of the image pixel under the mouse, or None."""
        if self._texture_data is None or self.state.zoom <= 0:
            return None
        mouse_pos = dpg.get_mouse_pos(local=False)
        canvas_pos = dpg.get_item_rect_min(self.canvas_tag)
        img_x = int((mouse_pos[0] - canvas_pos[0] - self.state.pan_x) / self.state.zoom)
        img_y = int((mouse_pos[1] - canvas_pos[1] - self.state.pan_y) / self.state.zoom)
        if 0 <= img_x < self.state.image_width and 0 <= img_y < self.state.image_height:
            return img_x, img_y, tuple(float(v) for v in self._texture_data[img_y, img_x])
        return None

    def mouse_over(self) -> bool:
        """True when the mouse is over this view's canvas and nothing covers it."""
        if self.canvas_tag is None or not dpg.does_item_exist(self.canvas_tag):
            return False
        if not dpg.is_item_hovered(self.window_tag):  # false when a popup/modal is on top
            return False
        mx, my = dpg.get_mouse_pos(local=False)
        x0, y0 = dpg.get_item_rect_min(self.canvas_tag)
        return x0 <= mx < x0 + self.width and y0 <= my < y0 + self.height

    def _on_mouse_click(self, sender, app_data) -> None:
        if not self.on_pixel_click or not self.mouse_over():
            return
        hit = self._pixel_under_mouse()
        if hit:
            self.on_pixel_click(*hit)

    def _on_right_click(self, sender, app_data) -> None:
        if self.on_right_click and self.mouse_over():
            self.on_right_click()

    def _on_file_drop(self, sender, app_data) -> None:
        """Handle file drop event."""
        if not self.on_file_drop:
            return
        
        import os
        
        # app_data contains the file path(s)
        paths = app_data if isinstance(app_data, (list, tuple)) else [app_data]
        
        for path in paths:
            if not isinstance(path, str):
                continue
            # Normalize path (handle quotes, etc.)
            path = path.strip().strip('"\'')
            if os.path.exists(path) and self._is_image_file(path):
                self.on_file_drop(path)
                break
    
    def _is_image_file(self, path: str) -> bool:
        """Check if file has an image extension."""
        ext = path.lower().split('.')[-1]
        return ext in {'png', 'jpg', 'jpeg', 'tif', 'tiff', 'bmp', 'webp'}
    
    def _on_mouse_wheel(self, sender, app_data) -> None:
        """Handle mouse wheel zoom."""
        if not self.mouse_over():
            return
        
        zoom_factor = 1.1 if app_data > 0 else 1/1.1
        new_zoom = float(np.clip(self.state.zoom * zoom_factor, 0.05, 20.0))
        
        # Get mouse position relative to canvas
        mouse_pos = dpg.get_mouse_pos(local=False)
        canvas_pos = dpg.get_item_rect_min(self.canvas_tag)
        rel_x = mouse_pos[0] - canvas_pos[0]
        rel_y = mouse_pos[1] - canvas_pos[1]

        # Zoom around mouse position
        self._zoom_at(rel_x, rel_y, new_zoom)
        
        if self.on_zoom_change:
            self.on_zoom_change(self.state.zoom)
    
    def _zoom_at(self, cx: float, cy: float, new_zoom: float) -> None:
        """Zoom centered at canvas coordinates."""
        if self.state.image_width == 0:
            return
        
        # Convert canvas coords to image coords
        img_cx = (cx - self.state.pan_x) / self.state.zoom
        img_cy = (cy - self.state.pan_y) / self.state.zoom
        
        # Update zoom
        self.state.zoom = new_zoom
        
        # Adjust pan to keep image point under cursor
        self.state.pan_x = cx - img_cx * self.state.zoom
        self.state.pan_y = cy - img_cy * self.state.zoom
        
        self._clamp_pan()
        self._dirty = True
        
        if self.on_pan_change:
            self.on_pan_change(self.state.pan_x, self.state.pan_y)
    
    def _on_mouse_drag(self, sender, app_data) -> None:
        """Handle middle mouse drag for pan."""
        if self._drag_origin is None:
            return
        # app_data = [button, total_dx, total_dy] measured from the start of the drag
        dx, dy = app_data[1], app_data[2]
        self.state.pan_x = self._drag_origin[0] + dx
        self.state.pan_y = self._drag_origin[1] + dy
        self._clamp_pan()
        self._dirty = True
        
        if self.on_pan_change:
            self.on_pan_change(self.state.pan_x, self.state.pan_y)
    
    def _on_drag_start(self, sender, app_data) -> None:
        """Remember the pan at the start of a drag that begins over this view."""
        if self._drag_origin is None and self.mouse_over():
            self._drag_origin = (self.state.pan_x, self.state.pan_y)

    def _on_drag_end(self, sender, app_data) -> None:
        self._drag_origin = None

    def _on_left_drag(self, sender, app_data) -> None:
        """Left drag pans the image (picking colors uses plain clicks)."""
        self._on_mouse_drag(sender, app_data)

    def _on_mouse_move(self, sender, app_data) -> None:
        """Handle mouse move for pixel info."""
        if not self.mouse_over():
            return
        
        hit = self._pixel_under_mouse()
        if hit and self.on_pixel_hover:
            self.on_pixel_hover(*hit)
    
    def _clamp_pan(self) -> None:
        """Clamp pan to keep image visible."""
        if self.state.image_width == 0:
            return
        
        img_w = self.state.image_width * self.state.zoom
        img_h = self.state.image_height * self.state.zoom
        
        # Allow some over-pan but not too much
        max_pan_x = self.width - img_w if img_w < self.width else 0
        max_pan_y = self.height - img_h if img_h < self.height else 0
        min_pan_x = self.width - img_w if img_w > self.width else 0
        min_pan_y = self.height - img_h if img_h > self.height else 0
        
        self.state.pan_x = np.clip(self.state.pan_x, min_pan_x, max_pan_x)
        self.state.pan_y = np.clip(self.state.pan_y, min_pan_y, max_pan_y)
    
    def set_image(self, image: np.ndarray) -> None:
        """Set the image to display."""
        if image is None:
            return
        
        # Ensure RGBA float32
        if image.dtype != np.float32:
            image = image.astype(np.float32)
        if image.ndim == 2:
            image = np.repeat(image[:, :, None], 3, axis=2)
        if image.shape[2] > 4:
            # Extra ink channels (W1/W2...) are not displayable: show RGBA only
            image = image[:, :, :4]
        if image.shape[2] == 3:
            h, w = image.shape[:2]
            rgba = np.zeros((h, w, 4), dtype=np.float32)
            rgba[:, :, :3] = image
            rgba[:, :, 3] = 1.0
            image = rgba
        
        self._texture_data = np.ascontiguousarray(np.clip(image, 0, 1), dtype=np.float32)
        h, w = image.shape[:2]
        size_changed = (w != self._tex_w or h != self._tex_h)
        self.state.image_height, self.state.image_width = h, w

        flat = self._texture_data.ravel()
        if size_changed or self.texture_tag is None:
            # Raw textures have a fixed size in DPG: recreate when dimensions change
            old_tag = self.texture_tag
            with dpg.texture_registry(show=False):
                self.texture_tag = dpg.add_raw_texture(w, h, flat, format=dpg.mvFormat_Float_rgba)
            self._tex_w, self._tex_h = w, h
            if self.image_tag is not None:
                dpg.configure_item(self.image_tag, texture_tag=self.texture_tag)
            if old_tag is not None and dpg.does_item_exist(old_tag):
                dpg.delete_item(old_tag)
            # New image size: fit to window
            self.fit_to_window()
        else:
            dpg.set_value(self.texture_tag, flat)
        self._dirty = False

    def clear_image(self) -> None:
        """Remove the displayed image."""
        self._texture_data = None
        self.state.image_width = self.state.image_height = 0
        if self.image_tag is not None:
            dpg.configure_item(self.image_tag, pmin=(0, 0), pmax=(0, 0))

    def set_checkerboard(self, enabled: bool) -> None:
        """Show/hide the transparency checkerboard."""
        self._show_checkerboard = enabled
        if dpg.does_item_exist(f"{self.label}_bg"):
            dpg.configure_item(f"{self.label}_bg", show=enabled)
    
    def update_texture(self) -> None:
        """Texture data is uploaded in set_image; kept for API compatibility."""
        self._dirty = False
    
    def render(self) -> None:
        """Render the image at current zoom/pan."""
        if self._texture_data is None or self.image_tag is None:
            return
        
        # Calculate display rect
        disp_w = self.state.image_width * self.state.zoom
        disp_h = self.state.image_height * self.state.zoom
        
        x1 = self.state.pan_x
        y1 = self.state.pan_y
        x2 = x1 + disp_w
        y2 = y1 + disp_h
        
        # Update draw image
        dpg.configure_item(self.image_tag, texture_tag=self.texture_tag,
                          pmin=(x1, y1), pmax=(x2, y2))
    
    def fit_to_window(self) -> None:
        """Fit image to window."""
        if self.state.image_width == 0:
            return
        
        scale_x = self.width / self.state.image_width
        scale_y = self.height / self.state.image_height
        self.state.zoom = min(scale_x, scale_y) * 0.95  # Small margin
        self.state.pan_x = (self.width - self.state.image_width * self.state.zoom) / 2
        self.state.pan_y = (self.height - self.state.image_height * self.state.zoom) / 2
        self._dirty = True
        
        if self.on_zoom_change:
            self.on_zoom_change(self.state.zoom)
    
    def set_zoom(self, zoom: float) -> None:
        """Set specific zoom level."""
        self.state.zoom = float(np.clip(zoom, 0.05, 20.0))
        # Re-center at the new zoom
        self.state.pan_x = (self.width - self.state.image_width * self.state.zoom) / 2
        self.state.pan_y = (self.height - self.state.image_height * self.state.zoom) / 2
        self._dirty = True
    
    def set_pan(self, x: float, y: float) -> None:
        """Set pan position."""
        self.state.pan_x = x
        self.state.pan_y = y
        self._clamp_pan()
        self._dirty = True
    
    def sync_from(self, other: 'ImageView') -> None:
        """Sync zoom/pan from another view."""
        self.state.zoom = other.state.zoom
        self.state.pan_x = other.state.pan_x
        self.state.pan_y = other.state.pan_y
        self._dirty = True
    
    def set_eyedropper_mode(self, enabled: bool) -> None:
        """Enable/disable eyedropper mode."""
        self._eyedropper_mode = enabled
        # Could change cursor here
    
    def get_state(self) -> ViewState:
        return ViewState(
            zoom=self.state.zoom,
            pan_x=self.state.pan_x,
            pan_y=self.state.pan_y,
            width=self.width,
            height=self.height,
            image_width=self.state.image_width,
            image_height=self.state.image_height
        )
    
    def set_size(self, width: int, height: int) -> None:
        """Resize the view (canvas + checkerboard), keeping the image fitted."""
        width, height = int(max(50, width)), int(max(50, height))
        if (width, height) == (self.width, self.height):
            return
        self.width, self.height = width, height
        if self.canvas_tag:
            dpg.configure_item(self.canvas_tag, width=width, height=height)
        self._create_checkerboard()
        self.fit_to_window()
