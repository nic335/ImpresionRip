"""Layout and nesting engine for gang runs."""

from __future__ import annotations
from dataclasses import dataclass
from typing import List, Tuple, Optional, Dict, Any
import numpy as np
from enum import Enum


class NestingPattern(Enum):
    GRID = "grid"
    BRICK = "brick"
    HEXAGONAL = "hexagonal"
    TRUE_SHAPE = "true_shape"


@dataclass
class LayoutItem:
    """An item to be placed on the layout."""
    image: np.ndarray  # RGBA image
    name: str = ""
    quantity: int = 1
    width_mm: float = 0
    height_mm: float = 0
    rotation: float = 0  # degrees
    mirror_x: bool = False
    mirror_y: bool = False
    metadata: Dict[str, Any] = None
    
    def __post_init__(self):
        if self.metadata is None:
            self.metadata = {}


@dataclass
class SheetConfig:
    """Sheet/roll configuration."""
    width_mm: float = 300
    height_mm: float = 0  # 0 = continuous roll
    margin_mm: float = 5
    gutter_mm: float = 3
    bleed_mm: float = 3
    registration_marks: bool = True
    color_bars: bool = True


@dataclass
class PlacedItem:
    """An item placed at a specific position."""
    item: LayoutItem
    x_mm: float
    y_mm: float
    rotation: float
    mirror_x: bool
    mirror_y: bool
    sheet_index: int = 0


class LayoutEngine:
    """Layout and nesting engine."""
    
    def __init__(self, config: SheetConfig):
        self.config = config
        self.placed_items: List[PlacedItem] = []
        self.sheets_used: int = 0
        self.total_area_mm2: float = 0
        self.utilization: float = 0.0
    
    def add_item(self, item: LayoutItem, quantity: Optional[int] = None) -> None:
        """Add item(s) to layout queue."""
        qty = quantity or item.quantity
        for _ in range(qty):
            self._place_item(item)
    
    def _place_item(self, item: LayoutItem) -> None:
        """Place a single item using simple grid packing."""
        # Simple grid packing for now
        item_w = item.width_mm + self.config.gutter_mm
        item_h = item.height_mm + self.config.gutter_mm
        
        # Find first available position
        x = self.config.margin_mm + self.config.bleed_mm
        y = self.config.margin_mm + self.config.bleed_mm
        row_height = 0
        
        # Check existing items for overlap
        for placed in self.placed_items:
            px = placed.x_mm
            py = placed.y_mm
            pw = item.width_mm + self.config.gutter_mm
            ph = item.height_mm + self.config.gutter_mm
            
            # Simple overlap check
            if (x < px + pw and x + item_w > px and 
                y < py + ph and y + item_h > py):
                # Move to next position
                x += item_w
                if x + item_w > self.config.width_mm - self.config.margin_mm - self.config.bleed_mm:
                    x = self.config.margin_mm + self.config.bleed_mm
                    y += row_height + self.config.gutter_mm
                    row_height = 0
        
        placed = PlacedItem(
            item=item,
            x_mm=x,
            y_mm=y,
            rotation=item.rotation,
            mirror_x=item.mirror_x,
            mirror_y=item.mirror_y,
            sheet_index=self.sheets_used
        )
        self.placed_items.append(placed)
        self.total_area_mm2 += item.width_mm * item.height_mm
        
        # Update row height
        row_height = max(row_height, item.height_mm)
        
        # Check if we need new sheet
        if self.config.height_mm > 0:
            if y + item_h > self.config.height_mm - self.config.margin_mm - self.config.bleed_mm:
                self.sheets_used += 1
    
    def nest_items(self, items: List[LayoutItem], 
                   pattern: NestingPattern = NestingPattern.GRID) -> List[PlacedItem]:
        """Nest multiple items efficiently."""
        self.placed_items.clear()
        self.sheets_used = 0
        self.total_area_mm2 = 0
        
        if pattern == NestingPattern.GRID:
            for item in items:
                for _ in range(item.quantity):
                    self._place_item(item)
        elif pattern == NestingPattern.BRICK:
            self._nest_brick(items)
        elif pattern == NestingPattern.HEXAGONAL:
            self._nest_hexagonal(items)
        else:
            # True shape nesting would require external library
            for item in items:
                for _ in range(item.quantity):
                    self._place_item(item)
        
        # Calculate utilization
        if self.config.height_mm > 0:
            sheet_area = self.config.width_mm * self.config.height_mm * (self.sheets_used + 1)
        else:
            # For roll, estimate based on last item position
            max_y = max((p.y_mm + p.item.height_mm for p in self.placed_items), default=0)
            sheet_area = self.config.width_mm * (max_y + self.config.margin_mm + self.config.bleed_mm)
        
        self.utilization = self.total_area_mm2 / sheet_area if sheet_area > 0 else 0
        
        return self.placed_items
    
    def _nest_brick(self, items: List[LayoutItem]) -> None:
        """Brick pattern nesting (staggered rows)."""
        # Simplified implementation
        self._nest_grid(items, stagger=True)
    
    def _nest_hexagonal(self, items: List[LayoutItem]) -> None:
        """Hexagonal close packing."""
        # Simplified implementation
        self._nest_grid(items, stagger=True, hex_spacing=True)
    
    def _nest_grid(self, items: List[LayoutItem], stagger: bool = False, 
                   hex_spacing: bool = False) -> None:
        """Grid nesting with optional staggering."""
        # Use simple grid for now
        for item in items:
            for _ in range(item.quantity):
                self._place_item(item)
    
    def generate_preview(self, dpi: int = 150) -> np.ndarray:
        """Generate layout preview image."""
        if not self.placed_items:
            return np.zeros((100, 100, 4), dtype=np.float32)
        
        # Calculate required canvas size
        max_x = max(p.x_mm + p.item.width_mm for p in self.placed_items)
        max_y = max(p.y_mm + p.item.height_mm for p in self.placed_items)
        
        canvas_w_mm = max_x + self.config.margin_mm + self.config.bleed_mm
        canvas_h_mm = max_y + self.config.margin_mm + self.config.bleed_mm
        
        # Convert to pixels
        mm_per_inch = 25.4
        canvas_w_px = int(canvas_w_mm * dpi / mm_per_inch)
        canvas_h_px = int(canvas_h_mm * dpi / mm_per_inch)
        
        # Create canvas with checkerboard for transparency
        from impresionrip.utils.image_utils import create_checkerboard
        canvas = create_checkerboard(canvas_w_px, canvas_h_px)
        
        # Place each item
        for placed in self.placed_items:
            item_img = placed.item.image
            if item_img is None:
                continue
            
            # Convert mm to pixels
            x_px = int((placed.x_mm) * dpi / mm_per_inch)
            y_px = int((placed.y_mm) * dpi / mm_per_inch)
            w_px = int(placed.item.width_mm * dpi / mm_per_inch)
            h_px = int(placed.item.height_mm * dpi / mm_per_inch)
            
            # Resize item
            from impresionrip.utils.image_utils import resize_image
            item_resized = resize_image(item_img, w_px, h_px)
            
            # Apply transforms
            if placed.mirror_x:
                item_resized = np.fliplr(item_resized)
            if placed.mirror_y:
                item_resized = np.flipud(item_resized)
            if placed.rotation != 0:
                from scipy.ndimage import rotate
                item_resized = rotate(item_resized, placed.rotation, reshape=False, 
                                     mode='constant', cval=0)
            
            # Composite onto canvas
            y_end = min(y_px + h_px, canvas_h_px)
            x_end = min(x_px + w_px, canvas_w_px)
            h_actual = y_end - y_px
            w_actual = x_end - x_px
            
            if h_actual > 0 and w_actual > 0:
                alpha = item_resized[:h_actual, :w_actual, 3:4]
                canvas[y_px:y_end, x_px:x_end] = (
                    canvas[y_px:y_end, x_px:x_end] * (1 - alpha) + 
                    item_resized[:h_actual, :w_actual, :3] * alpha
                )
        
        return canvas
    
    def get_report(self) -> Dict[str, Any]:
        """Generate nesting report."""
        return {
            "sheets_used": self.sheets_used + 1,
            "total_items": len(self.placed_items),
            "total_area_mm2": self.total_area_mm2,
            "utilization_percent": self.utilization * 100,
            "sheet_width_mm": self.config.width_mm,
            "sheet_height_mm": self.config.height_mm if self.config.height_mm > 0 else "roll",
            "items": [
                {
                    "name": p.item.name,
                    "x_mm": round(p.x_mm, 2),
                    "y_mm": round(p.y_mm, 2),
                    "rotation": p.rotation,
                    "sheet": p.sheet_index,
                }
                for p in self.placed_items
            ]
        }


def create_layout_from_images(images: List[np.ndarray], names: List[str],
                              sizes_mm: List[Tuple[float, float]],
                              config: SheetConfig) -> LayoutEngine:
    """Create layout engine from list of images."""
    engine = LayoutEngine(config)
    for img, name, (w, h) in zip(images, names, sizes_mm):
        item = LayoutItem(
            image=img,
            name=name,
            width_mm=w,
            height_mm=h,
            quantity=1
        )
        engine.add_item(item)
    return engine