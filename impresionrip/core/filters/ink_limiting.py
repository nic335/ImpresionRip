"""Ink limiting and linearization filter."""

from __future__ import annotations
import numpy as np
from typing import Dict, List, Optional
from scipy.interpolate import interp1d

from .base import Filter, FilterParameter, register_filter
from impresionrip.utils.image_utils import normalize_image


@register_filter
class InkLimitingFilter(Filter):
    """Ink limiting per channel and total ink limit."""
    
    FILTER_TYPE = "ink_limiting"
    DISPLAY_NAME = "Ink Limiting"
    DESCRIPTION = "Limit ink per channel and total ink coverage"
    
    PARAMETERS = [
        FilterParameter(
            name="limits_json",
            label="Channel Limits",
            param_type="json",
            default='{"C": 100, "M": 100, "Y": 90, "K": 100, "W": 80, "V": 50}',
            description="Per-channel ink limits as JSON"
        ),
        FilterParameter(
            name="total_limit",
            label="Total Ink Limit %",
            param_type="float",
            default=300.0,
            min_value=100.0,
            max_value=500.0,
            step=10.0,
            description="Maximum total ink coverage"
        ),
        FilterParameter(
            name="black_generation",
            label="Black Generation",
            param_type="choice",
            default="gcr",
            choices=["ucr", "gcr", "none"],
            description="Undercolor Removal (UCR) or Gray Component Replacement (GCR)"
        ),
        FilterParameter(
            name="black_start",
            label="Black Start",
            param_type="float",
            default=0.4,
            min_value=0.0,
            max_value=1.0,
            step=0.05,
            description="Where black begins to replace CMY"
        ),
        FilterParameter(
            name="black_width",
            label="Black Width",
            param_type="float",
            default=0.6,
            min_value=0.1,
            max_value=1.0,
            step=0.05,
            description="Range of black replacement"
        ),
    ]

    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        import json
        limits_json = self._params.get("limits_json", "{}")
        try:
            self._limits = json.loads(limits_json)
        except:
            self._limits = {"C": 100, "M": 100, "Y": 90, "K": 100, "W": 80, "V": 50}

    def _rgb_to_cmyk(self, rgb: np.ndarray) -> np.ndarray:
        """Convert RGB to CMYK."""
        # Simple conversion
        r, g, b = rgb[:, :, 0], rgb[:, :, 1], rgb[:, :, 2]
        k = 1 - np.maximum(np.maximum(r, g), b)
        c = (1 - r - k) / (1 - k + 1e-10)
        m = (1 - g - k) / (1 - k + 1e-10)
        y = (1 - b - k) / (1 - k + 1e-10)
        return np.stack([c, m, y, k], axis=-1)

    def _cmyk_to_rgb(self, cmyk: np.ndarray) -> np.ndarray:
        """Convert CMYK to RGB."""
        c, m, y, k = cmyk[:, :, 0], cmyk[:, :, 1], cmyk[:, :, 2], cmyk[:, :, 3]
        r = 1 - np.minimum(1, c * (1 - k) + k)
        g = 1 - np.minimum(1, m * (1 - k) + k)
        b = 1 - np.minimum(1, y * (1 - k) + k)
        return np.stack([r, g, b], axis=-1)

    def process(self, image: np.ndarray) -> np.ndarray:
        if not self.enabled:
            return image
        
        image = normalize_image(image)
        h, w, c = image.shape
        result = image.copy()
        
        if c < 3:
            return image
        
        # Convert to CMYK for ink limiting
        cmyk = self._rgb_to_cmyk(image[:, :, :3])
        
        # Apply per-channel limits
        channel_names = ["C", "M", "Y", "K"]
        for i, name in enumerate(channel_names):
            limit = self._limits.get(name, 100) / 100.0
            cmyk[:, :, i] = np.minimum(cmyk[:, :, i], limit)
        
        # Apply total ink limit
        total_limit = self._params.get("total_limit", 300) / 100.0
        total_ink = np.sum(cmyk, axis=2)
        over_limit = total_ink > total_limit
        if np.any(over_limit):
            # Scale down proportionally
            scale = np.where(over_limit, total_limit / (total_ink + 1e-10), 1.0)
            cmyk = cmyk * scale[:, :, np.newaxis]
        
        # Apply black generation
        bg_mode = self._params.get("black_generation", "gcr")
        if bg_mode != "none":
            black_start = self._params.get("black_start", 0.4)
            black_width = self._params.get("black_width", 0.6)
            
            # Calculate gray component
            gray = np.minimum(np.minimum(cmyk[:, :, 0], cmyk[:, :, 1]), cmyk[:, :, 2])
            
            if bg_mode == "ucr":
                # UCR: remove gray from CMY, add to K
                removal = gray * 0.8  # UCR typically removes 80% of gray
                cmyk[:, :, 0] -= removal
                cmyk[:, :, 1] -= removal
                cmyk[:, :, 2] -= removal
                cmyk[:, :, 3] += removal
            elif bg_mode == "gcr":
                # GCR: replace gray with black based on curve
                # Smooth transition from black_start to black_start + black_width
                factor = np.clip((gray - black_start) / black_width, 0, 1)
                # Smoothstep
                factor = factor * factor * (3 - 2 * factor)
                removal = gray * factor
                cmyk[:, :, 0] -= removal
                cmyk[:, :, 1] -= removal
                cmyk[:, :, 2] -= removal
                cmyk[:, :, 3] += removal
        
        # Clamp
        cmyk = np.clip(cmyk, 0, 1)
        
        # Convert back to RGB
        result[:, :, :3] = self._cmyk_to_rgb(cmyk)
        
        # Preserve alpha and extra channels
        if c >= 4:
            result[:, :, 3] = image[:, :, 3]
        if c > 4:
            result[:, :, 4:] = image[:, :, 4:]
        
        return result


@register_filter
class LinearizationFilter(Filter):
    """Per-channel linearization curves (1D LUTs)."""
    
    FILTER_TYPE = "linearization"
    DISPLAY_NAME = "Linearization"
    DESCRIPTION = "Apply per-channel calibration curves for printer linearization"
    
    PARAMETERS = [
        FilterParameter(
            name="curves_json",
            label="Calibration Curves",
            param_type="json",
            default="{}",
            description="Per-channel curves as JSON: {channel: [[in, out], ...]}"
        ),
        FilterParameter(
            name="enabled",
            label="Enable Linearization",
            param_type="bool",
            default=False,
            description="Enable linearization curves"
        ),
    ]

    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        import json
        curves_json = self._params.get("curves_json", "{}")
        try:
            curves_data = json.loads(curves_json)
            self._curves = {}
            for ch, points in curves_data.items():
                if len(points) >= 2:
                    x = [p[0] for p in points]
                    y = [p[1] for p in points]
                    self._curves[ch] = interp1d(x, y, kind='linear', 
                                                bounds_error=False, fill_value=(y[0], y[-1]))
        except:
            self._curves = {}

    def process(self, image: np.ndarray) -> np.ndarray:
        if not self.enabled or not self._curves:
            return image
        
        image = normalize_image(image)
        result = image.copy()
        h, w, c = image.shape
        
        # Channel mapping
        channel_map = {"R": 0, "G": 1, "B": 2, "C": 0, "M": 1, "Y": 2, "K": 3, "W": 3}
        
        for ch_name, curve_func in self._curves.items():
            ch_idx = channel_map.get(ch_name.upper())
            if ch_idx is not None and ch_idx < c:
                result[:, :, ch_idx] = np.clip(curve_func(image[:, :, ch_idx]), 0, 1)
        
        return result