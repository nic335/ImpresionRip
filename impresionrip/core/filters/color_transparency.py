"""Color to Transparency filter - makes selected colors transparent."""

from __future__ import annotations
import numpy as np
from dataclasses import dataclass
from typing import List, Tuple, Optional

from .base import Filter, FilterParameter, register_filter


@dataclass
class ColorTarget:
    """A single target color with tolerance settings."""
    color: Tuple[float, float, float]  # RGB 0-1
    tolerance: float = 0.1  # 0-1
    feather: float = 0.0  # 0-1, edge smoothing
    enabled: bool = True


@register_filter
class ColorTransparencyFilter(Filter):
    """Filter that makes specific colors transparent."""
    
    FILTER_TYPE = "color_transparency"
    DISPLAY_NAME = "Color to Transparency"
    DESCRIPTION = "Select colors to make fully transparent with adjustable tolerance and feathering"
    
    PARAMETERS = [
        FilterParameter(
            name="targets_json",
            label="Color Targets",
            param_type="json",
            default="[]",
            description="JSON serialized color targets (internal use)"
        ),
        FilterParameter(
            name="preview_mode",
            label="Preview Mode",
            param_type="choice",
            default="result",
            choices=["result", "mask", "original"],
            description="What to show in preview"
        ),
        FilterParameter(
            name="invert_mask",
            label="Invert Mask",
            param_type="bool",
            default=False,
            description="Invert the transparency mask (keep selected colors)"
        ),
        FilterParameter(
            name="global_feather",
            label="Global Feather",
            param_type="float",
            default=0.0,
            min_value=0.0,
            max_value=0.5,
            step=0.01,
            description="Global edge feathering radius"
        ),
    ]

    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        # Parse targets from JSON or use empty list
        import json
        targets_json = self._params.get("targets_json", "[]")
        try:
            targets_data = json.loads(targets_json)
            self._targets: List[ColorTarget] = [
                ColorTarget(
                    color=tuple(t["color"]),
                    tolerance=t.get("tolerance", 0.1),
                    feather=t.get("feather", 0.0),
                    enabled=t.get("enabled", True)
                )
                for t in targets_data
            ]
        except:
            self._targets = []

    def add_target(self, color: Tuple[float, float, float], 
                   tolerance: float = 0.1, feather: float = 0.0) -> None:
        """Add a new target color."""
        self._targets.append(ColorTarget(color=color, tolerance=tolerance, feather=feather))
        self._update_targets_json()

    def remove_target(self, index: int) -> bool:
        """Remove target at index."""
        if 0 <= index < len(self._targets):
            self._targets.pop(index)
            self._update_targets_json()
            return True
        return False

    def update_target(self, index: int, **kwargs) -> bool:
        """Update target properties."""
        if 0 <= index < len(self._targets):
            target = self._targets[index]
            for key, value in kwargs.items():
                if hasattr(target, key):
                    setattr(target, key, value)
            self._update_targets_json()
            return True
        return False

    def get_targets(self) -> List[ColorTarget]:
        """Get all targets."""
        return list(self._targets)

    def clear_targets(self) -> None:
        """Clear all targets."""
        self._targets.clear()
        self._update_targets_json()

    def _update_targets_json(self) -> None:
        """Sync targets to JSON parameter."""
        import json
        self._params["targets_json"] = json.dumps([
            {
                "color": list(t.color),
                "tolerance": t.tolerance,
                "feather": t.feather,
                "enabled": t.enabled
            }
            for t in self._targets
        ])

    def process(self, image: np.ndarray) -> np.ndarray:
        """Apply color transparency to image."""
        if not self.enabled or not self._targets:
            return image
        
        # Ensure RGBA
        if image.shape[2] == 3:
            h, w = image.shape[:2]
            rgba = np.zeros((h, w, 4), dtype=np.float32)
            rgba[:, :, :3] = image
            rgba[:, :, 3] = 1.0
            image = rgba
        
        result = image.copy()
        h, w = image.shape[:2]
        
        # Combine masks from all enabled targets
        combined_mask = np.zeros((h, w), dtype=np.float32)
        
        for target in self._targets:
            if not target.enabled:
                continue
            
            target_rgb = np.array(target.color, dtype=np.float32)
            # Calculate color distance (Euclidean in RGB)
            diff = image[:, :, :3] - target_rgb
            distance = np.sqrt(np.sum(diff * diff, axis=2))
            
            # Create mask based on tolerance
            tolerance = target.tolerance
            feather = target.feather + self._params.get("global_feather", 0.0)
            
            if feather > 0:
                # Smooth transition using smoothstep
                mask = 1.0 - np.clip((distance - tolerance + feather) / (2 * feather), 0, 1)
                mask = mask * mask * (3 - 2 * mask)  # Smoothstep
            else:
                # Hard threshold
                mask = (distance <= tolerance).astype(np.float32)
            
            combined_mask = np.maximum(combined_mask, mask)
        
        # Apply invert if needed
        if self._params.get("invert_mask", False):
            combined_mask = 1.0 - combined_mask
        
        # Apply to alpha channel
        result[:, :, 3] = result[:, :, 3] * (1.0 - combined_mask)
        
        # Handle preview mode
        preview_mode = self._params.get("preview_mode", "result")
        if preview_mode == "mask":
            # Show mask as grayscale
            result[:, :, :3] = combined_mask[:, :, np.newaxis]
            result[:, :, 3] = 1.0
        elif preview_mode == "original":
            # Show original (no change)
            pass
        
        return result

    def serialize(self) -> dict:
        """Serialize filter including targets."""
        data = super().serialize()
        data["targets"] = [
            {
                "color": list(t.color),
                "tolerance": t.tolerance,
                "feather": t.feather,
                "enabled": t.enabled
            }
            for t in self._targets
        ]
        return data

    @classmethod
    def deserialize(cls, data: dict) -> 'ColorTransparencyFilter':
        """Deserialize filter with targets."""
        targets = data.pop("targets", [])
        filter_obj = cls(**data.get("params", {}))
        filter_obj.enabled = data.get("enabled", True)
        filter_obj._targets = [
            ColorTarget(
                color=tuple(t["color"]),
                tolerance=t.get("tolerance", 0.1),
                feather=t.get("feather", 0.0),
                enabled=t.get("enabled", True)
            )
            for t in targets
        ]
        filter_obj._update_targets_json()
        return filter_obj