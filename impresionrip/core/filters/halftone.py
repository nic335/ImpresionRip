"""Halftone / Screening filter with multiple pattern types."""

from __future__ import annotations
import numpy as np
from dataclasses import dataclass
from typing import List, Tuple, Optional, Dict, Any
from enum import Enum

from .base import Filter, FilterParameter, register_filter
from impresionrip.utils.image_utils import normalize_image


class HalftonePattern(Enum):
    """Halftone pattern types."""
    ROUND_DOTS = "round_dots"
    SQUARE_DOTS = "square_dots"
    LINES_H = "lines_h"
    LINES_V = "lines_v"
    LINES_D45 = "lines_d45"
    LINES_D135 = "lines_d135"
    CROSS_HATCH = "cross_hatch"
    BAYER = "bayer"
    FM_STOCHASTIC = "fm_stochastic"


class ScreeningAlgorithm(Enum):
    """Screening algorithm types."""
    AM = "am"  # Amplitude Modulation (traditional dots)
    FM = "fm"  # Frequency Modulation (stochastic)
    HYBRID = "hybrid"  # AM + FM
    ERROR_DIFFUSION = "error_diffusion"  # Floyd-Steinberg etc.


@dataclass
class HalftoneLayer:
    """A single halftone layer configuration."""
    pattern: HalftonePattern = HalftonePattern.ROUND_DOTS
    algorithm: ScreeningAlgorithm = ScreeningAlgorithm.AM
    angle: float = 45.0  # degrees
    size: float = 4.0  # dot/line size in pixels
    frequency: float = 85.0  # LPI (lines per inch)
    channel: str = "K"  # C, M, Y, K, W, or "all"
    enabled: bool = True
    threshold_curve: List[List[float]] = None  # [[input, output], ...] 0-1
    
    def __post_init__(self):
        if self.threshold_curve is None:
            self.threshold_curve = [[0, 0], [0.5, 0.5], [1, 1]]


@register_filter
class HalftoneFilter(Filter):
    """Advanced halftone filter with multiple patterns and algorithms."""
    
    FILTER_TYPE = "halftone"
    DISPLAY_NAME = "Halftone / Screening"
    DESCRIPTION = "Create halftone patterns for fabric printing (dots, lines, cross-hatch, stochastic)"
    
    PARAMETERS = [
        FilterParameter(
            name="layers_json",
            label="Layers",
            param_type="json",
            default="[]",
            description="JSON serialized halftone layers"
        ),
        FilterParameter(
            name="global_angle",
            label="Global Angle",
            param_type="float",
            default=45.0,
            min_value=0.0,
            max_value=360.0,
            step=1.0,
            description="Global rotation angle for all layers"
        ),
        FilterParameter(
            name="global_size",
            label="Global Size",
            param_type="float",
            default=4.0,
            min_value=0.5,
            max_value=50.0,
            step=0.5,
            description="Global dot/line size multiplier"
        ),
        FilterParameter(
            name="ink_limit",
            label="Ink Limit %",
            param_type="float",
            default=100.0,
            min_value=0.0,
            max_value=100.0,
            step=1.0,
            description="Maximum ink coverage percentage"
        ),
        FilterParameter(
            name="anti_alias",
            label="Anti-aliasing",
            param_type="bool",
            default=True,
            description="Smooth pattern edges"
        ),
        FilterParameter(
            name="preserve_highlights",
            label="Preserve Highlights",
            param_type="bool",
            default=True,
            description="Keep bright areas from clipping"
        ),
    ]

    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        import json
        layers_json = self._params.get("layers_json", "[]")
        try:
            layers_data = json.loads(layers_json)
            self._layers: List[HalftoneLayer] = [
                HalftoneLayer(
                    pattern=HalftonePattern(l.get("pattern", "round_dots")),
                    algorithm=ScreeningAlgorithm(l.get("algorithm", "am")),
                    angle=l.get("angle", 45.0),
                    size=l.get("size", 4.0),
                    frequency=l.get("frequency", 85.0),
                    channel=l.get("channel", "K"),
                    enabled=l.get("enabled", True),
                    threshold_curve=l.get("threshold_curve", [[0, 0], [0.5, 0.5], [1, 1]])
                )
                for l in layers_data
            ]
            # If no layers loaded, create default
            if not self._layers:
                self._layers = [
                    HalftoneLayer(
                        pattern=HalftonePattern.ROUND_DOTS,
                        algorithm=ScreeningAlgorithm.AM,
                        angle=45.0,
                        size=4.0,
                        frequency=85.0,
                        channel="K",
                        enabled=True
                    )
                ]
        except:
            # Default: single round dot layer for K channel
            self._layers = [
                HalftoneLayer(
                    pattern=HalftonePattern.ROUND_DOTS,
                    algorithm=ScreeningAlgorithm.AM,
                    angle=45.0,
                    size=4.0,
                    frequency=85.0,
                    channel="K",
                    enabled=True
                )
            ]
        self._update_layers_json()

    def _update_layers_json(self) -> None:
        """Sync layers to JSON parameter."""
        import json
        self._params["layers_json"] = json.dumps([
            {
                "pattern": l.pattern.value,
                "algorithm": l.algorithm.value,
                "angle": l.angle,
                "size": l.size,
                "frequency": l.frequency,
                "channel": l.channel,
                "enabled": l.enabled,
                "threshold_curve": l.threshold_curve
            }
            for l in self._layers
        ])

    def add_layer(self, layer: HalftoneLayer) -> None:
        """Add a halftone layer."""
        self._layers.append(layer)
        self._update_layers_json()

    def remove_layer(self, index: int) -> bool:
        """Remove layer at index."""
        if 0 <= index < len(self._layers):
            self._layers.pop(index)
            self._update_layers_json()
            return True
        return False

    def get_layers(self) -> List[HalftoneLayer]:
        return list(self._layers)

    def set_layer(self, index: int, layer: HalftoneLayer) -> bool:
        if 0 <= index < len(self._layers):
            self._layers[index] = layer
            self._update_layers_json()
            return True
        return False

    def process(self, image: np.ndarray) -> np.ndarray:
        """Apply halftone screening to image."""
        if not self.enabled or not self._layers:
            return image
        
        image = normalize_image(image)
        h, w = image.shape[:2]
        result = image.copy()
        
        # Get luminance for screening
        # Use standard luminance formula
        lum = (0.2126 * image[:, :, 0] + 
               0.7152 * image[:, :, 1] + 
               0.0722 * image[:, :, 2])
        
        # Process each layer
        for layer in self._layers:
            if not layer.enabled:
                continue
            
            # Determine which channels this layer affects
            channels = self._get_channels(layer.channel, image.shape[2])
            
            for ch in channels:
                channel_data = image[:, :, ch]
                
                # Generate halftone pattern
                pattern = self._generate_pattern(
                    lum, layer, (h, w), ch
                )
                
                # Apply threshold curve
                pattern = self._apply_threshold_curve(pattern, layer.threshold_curve)
                
                # Apply ink limit
                ink_limit = self._params.get("ink_limit", 100.0) / 100.0
                pattern = np.clip(pattern * ink_limit, 0, 1)
                
                # Combine with channel (multiply for screening effect)
                result[:, :, ch] = channel_data * pattern
        
        # Preserve alpha
        if image.shape[2] == 4:
            result[:, :, 3] = image[:, :, 3]
        
        return result

    def _get_channels(self, channel_spec: str, num_channels: int) -> List[int]:
        """Parse channel specification to list of channel indices."""
        channel_map = {"R": 0, "G": 1, "B": 2, "C": 0, "M": 1, "Y": 2, "K": 3, "W": 3, "A": 3}
        if channel_spec.lower() == "all":
            return list(range(min(3, num_channels)))  # RGB only
        elif channel_spec.upper() in channel_map:
            idx = channel_map[channel_spec.upper()]
            return [idx] if idx < num_channels else []
        return []

    def _generate_pattern(self, luminance: np.ndarray, layer: HalftoneLayer, 
                          shape: Tuple[int, int], channel: int) -> np.ndarray:
        """Generate halftone pattern for a layer."""
        h, w = shape
        angle = np.deg2rad(layer.angle + self._params.get("global_angle", 0))
        size = layer.size * self._params.get("global_size", 1.0)
        freq = layer.frequency
        
        # Create coordinate grids
        y, x = np.mgrid[0:h, 0:w]
        
        # Rotate coordinates
        cx, cy = w / 2, h / 2
        x_rot = (x - cx) * np.cos(angle) - (y - cy) * np.sin(angle)
        y_rot = (x - cx) * np.sin(angle) + (y - cy) * np.cos(angle)
        
        pattern = np.zeros((h, w), dtype=np.float32)
        
        if layer.pattern in (HalftonePattern.ROUND_DOTS, HalftonePattern.SQUARE_DOTS):
            pattern = self._generate_dots(x_rot, y_rot, size, freq, layer.pattern)
        elif layer.pattern in (HalftonePattern.LINES_H, HalftonePattern.LINES_V, 
                               HalftonePattern.LINES_D45, HalftonePattern.LINES_D135):
            pattern = self._generate_lines(x_rot, y_rot, size, freq, layer.pattern)
        elif layer.pattern == HalftonePattern.CROSS_HATCH:
            pattern = self._generate_cross_hatch(x_rot, y_rot, size, freq)
        elif layer.pattern == HalftonePattern.BAYER:
            pattern = self._generate_bayer(x_rot, y_rot, size)
        elif layer.pattern == HalftonePattern.FM_STOCHASTIC:
            pattern = self._generate_fm_stochastic(luminance, size, freq)
        
        # Apply anti-aliasing if enabled
        if self._params.get("anti_alias", True):
            pattern = self._anti_alias_pattern(pattern)
        
        return pattern

    def _generate_dots(self, x: np.ndarray, y: np.ndarray, 
                       size: float, freq: float, pattern_type: HalftonePattern) -> np.ndarray:
        """Generate round or square dot pattern."""
        # Calculate dot spacing from frequency (LPI -> pixels per dot)
        # Assuming 300 DPI reference
        dpi = 300
        spacing = dpi / freq
        
        # Create grid
        grid_x = np.round(x / spacing) * spacing
        grid_y = np.round(y / spacing) * spacing
        
        # Distance from grid centers
        dx = x - grid_x
        dy = y - grid_y
        dist = np.sqrt(dx**2 + dy**2)
        
        if pattern_type == HalftonePattern.ROUND_DOTS:
            # Round dots - distance from center
            radius = size / 2
            pattern = 1.0 - np.clip(dist / radius, 0, 1)
        else:
            # Square dots
            half_size = size / 2
            pattern = (np.abs(dx) <= half_size) & (np.abs(dy) <= half_size)
            pattern = pattern.astype(np.float32)
        
        return pattern

    def _generate_lines(self, x: np.ndarray, y: np.ndarray,
                        size: float, freq: float, pattern_type: HalftonePattern) -> np.ndarray:
        """Generate line patterns."""
        dpi = 300
        spacing = dpi / freq
        
        if pattern_type == HalftonePattern.LINES_H:
            # Horizontal lines - vary in Y
            pos = np.mod(y, spacing)
            pattern = 1.0 - np.clip(np.abs(pos - spacing/2) / (size/2), 0, 1)
        elif pattern_type == HalftonePattern.LINES_V:
            # Vertical lines - vary in X
            pos = np.mod(x, spacing)
            pattern = 1.0 - np.clip(np.abs(pos - spacing/2) / (size/2), 0, 1)
        elif pattern_type == HalftonePattern.LINES_D45:
            # Diagonal 45°
            pos = np.mod(x + y, spacing * np.sqrt(2))
            pattern = 1.0 - np.clip(np.abs(pos - spacing*np.sqrt(2)/2) / (size/2), 0, 1)
        else:  # LINES_D135
            pos = np.mod(x - y, spacing * np.sqrt(2))
            pattern = 1.0 - np.clip(np.abs(pos - spacing*np.sqrt(2)/2) / (size/2), 0, 1)
        
        return pattern

    def _generate_cross_hatch(self, x: np.ndarray, y: np.ndarray,
                              size: float, freq: float) -> np.ndarray:
        """Generate cross-hatch (two line angles)."""
        lines1 = self._generate_lines(x, y, size, freq, HalftonePattern.LINES_D45)
        lines2 = self._generate_lines(x, y, size, freq, HalftonePattern.LINES_D135)
        # Combine - multiply for intersection effect
        return lines1 * lines2

    def _generate_bayer(self, x: np.ndarray, y: np.ndarray, size: float) -> np.ndarray:
        """Generate Bayer matrix dithering pattern."""
        # 8x8 Bayer matrix
        bayer_8 = np.array([
            [0, 32, 8, 40, 2, 34, 10, 42],
            [48, 16, 56, 24, 50, 18, 58, 26],
            [12, 44, 4, 36, 14, 46, 6, 38],
            [60, 28, 52, 20, 62, 30, 54, 22],
            [3, 35, 11, 43, 1, 33, 9, 41],
            [51, 19, 59, 27, 49, 17, 57, 25],
            [15, 47, 7, 39, 13, 45, 5, 37],
            [63, 31, 55, 23, 61, 29, 53, 21],
        ]) / 64.0
        
        h, w = x.shape
        pattern = np.zeros((h, w), dtype=np.float32)
        
        # Tile bayer matrix
        for i in range(8):
            for j in range(8):
                mask = (np.mod(np.floor(y), 8) == i) & (np.mod(np.floor(x), 8) == j)
                pattern[mask] = bayer_8[i, j]
        
        # Scale by size
        threshold = size / 10.0
        return (pattern < threshold).astype(np.float32)

    def _generate_fm_stochastic(self, luminance: np.ndarray, size: float, freq: float) -> np.ndarray:
        """Generate FM stochastic screening (blue noise approximation)."""
        h, w = luminance.shape
        # Use blue noise pattern (simplified - use random with blue noise characteristics)
        np.random.seed(42)  # Deterministic
        noise = np.random.rand(h, w).astype(np.float32)
        
        # Apply simple blue noise filtering (difference of Gaussians)
        from scipy.ndimage import gaussian_filter
        blur1 = gaussian_filter(noise, sigma=size/2)
        blur2 = gaussian_filter(noise, sigma=size)
        blue_noise = blur1 - blur2 * 0.5
        blue_noise = (blue_noise - blue_noise.min()) / (blue_noise.max() - blue_noise.min())
        
        # Threshold by luminance
        return (blue_noise < luminance).astype(np.float32)

    def _apply_threshold_curve(self, pattern: np.ndarray, 
                               curve: List[List[float]]) -> np.ndarray:
        """Apply threshold curve to pattern."""
        if not curve or len(curve) < 2:
            return pattern
        
        # Simple linear interpolation of curve
        x_vals = [p[0] for p in curve]
        y_vals = [p[1] for p in curve]
        
        # Apply curve: input pattern value -> output
        return np.interp(pattern, x_vals, y_vals)

    def _anti_alias_pattern(self, pattern: np.ndarray) -> np.ndarray:
        """Apply anti-aliasing to pattern edges."""
        from scipy.ndimage import gaussian_filter
        return gaussian_filter(pattern, sigma=0.5)

    def serialize(self) -> dict:
        data = super().serialize()
        data["layers"] = [
            {
                "pattern": l.pattern.value,
                "algorithm": l.algorithm.value,
                "angle": l.angle,
                "size": l.size,
                "frequency": l.frequency,
                "channel": l.channel,
                "enabled": l.enabled,
                "threshold_curve": l.threshold_curve
            }
            for l in self._layers
        ]
        return data

    @classmethod
    def deserialize(cls, data: dict) -> 'HalftoneFilter':
        layers_data = data.pop("layers", [])
        filter_obj = cls(**data.get("params", {}))
        filter_obj.enabled = data.get("enabled", True)
        filter_obj._layers = [
            HalftoneLayer(
                pattern=HalftonePattern(l["pattern"]),
                algorithm=ScreeningAlgorithm(l.get("algorithm", "am")),
                angle=l["angle"],
                size=l["size"],
                frequency=l["frequency"],
                channel=l["channel"],
                enabled=l["enabled"],
                threshold_curve=l.get("threshold_curve", [[0, 0], [0.5, 0.5], [1, 1]])
            )
            for l in layers_data
        ]
        filter_obj._update_layers_json()
        return filter_obj