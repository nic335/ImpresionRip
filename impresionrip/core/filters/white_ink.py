"""White Ink / Underbase filter for DTF printing."""

from __future__ import annotations
import numpy as np
from dataclasses import dataclass
from typing import List, Tuple, Optional
from scipy.ndimage import binary_erosion, binary_dilation, gaussian_filter

from .base import Filter, FilterParameter, register_filter
from impresionrip.utils.image_utils import normalize_image


class WhiteInkMode(str):
    SOLID = "solid"
    CHOKE = "choke"
    SPREAD = "spread"
    VARIABLE = "variable"


@dataclass
class WhiteChannelConfig:
    """Configuration for a single white channel (W1, W2)."""
    mode: str = WhiteInkMode.VARIABLE
    choke_mm: float = 0.0
    spread_mm: float = 0.0
    choke_px: int = 0
    spread_px: int = 0
    enabled: bool = True


@register_filter
class WhiteInkFilter(Filter):
    """Generate white ink underbase for DTF/DTG printing."""
    
    FILTER_TYPE = "white_ink"
    DISPLAY_NAME = "White Ink Underbase"
    DESCRIPTION = "Generate white underbase with choke/spread for DTF printing (supports dual W1/W2 channels)"
    
    PARAMETERS = [
        FilterParameter(
            name="enabled",
            label="Enable White Ink",
            param_type="bool",
            default=True,
            description="Enable white ink generation"
        ),
        FilterParameter(
            name="mode",
            label="Mode",
            param_type="choice",
            default=WhiteInkMode.VARIABLE,
            choices=[WhiteInkMode.SOLID, WhiteInkMode.CHOKE, WhiteInkMode.SPREAD, WhiteInkMode.VARIABLE],
            description="Underbase generation mode"
        ),
        FilterParameter(
            name="dpi",
            label="Print DPI",
            param_type="int",
            default=300,
            min_value=72,
            max_value=1440,
            step=1,
            description="Printer resolution for mm/px conversion"
        ),
        # W1 Channel settings
        FilterParameter(
            name="w1_enabled",
            label="W1 Enabled",
            param_type="bool",
            default=True,
            description="Enable first white channel"
        ),
        FilterParameter(
            name="w1_mode",
            label="W1 Mode",
            param_type="choice",
            default="invaginate",
            choices=["invaginate", "extend", "normal"],
            description="W1 choke/spread mode (invaginate=choke, extend=spread)"
        ),
        FilterParameter(
            name="w1_choke_mm",
            label="W1 Choke (mm)",
            param_type="float",
            default=0.20,
            min_value=0.0,
            max_value=5.0,
            step=0.05,
            description="W1 choke amount in mm"
        ),
        FilterParameter(
            name="w1_spread_mm",
            label="W1 Spread (mm)",
            param_type="float",
            default=0.0,
            min_value=0.0,
            max_value=5.0,
            step=0.05,
            description="W1 spread amount in mm"
        ),
        # W2 Channel settings
        FilterParameter(
            name="w2_enabled",
            label="W2 Enabled",
            param_type="bool",
            default=True,
            description="Enable second white channel"
        ),
        FilterParameter(
            name="w2_mode",
            label="W2 Mode",
            param_type="choice",
            default="extend",
            choices=["invaginate", "extend", "normal"],
            description="W2 choke/spread mode"
        ),
        FilterParameter(
            name="w2_choke_mm",
            label="W2 Choke (mm)",
            param_type="float",
            default=0.0,
            min_value=0.0,
            max_value=5.0,
            step=0.05,
            description="W2 choke amount in mm"
        ),
        FilterParameter(
            name="w2_spread_mm",
            label="W2 Spread (mm)",
            param_type="float",
            default=0.20,
            min_value=0.0,
            max_value=5.0,
            step=0.05,
            description="W2 spread amount in mm"
        ),
        # Density curve
        FilterParameter(
            name="density_curve",
            label="Density Curve",
            param_type="curve",
            default=[[0, 0], [0.25, 0.5], [0.5, 0.8], [0.75, 0.95], [1, 1]],
            description="Input alpha -> White opacity mapping"
        ),
        FilterParameter(
            name="min_threshold",
            label="Min White Threshold",
            param_type="float",
            default=0.05,
            min_value=0.0,
            max_value=0.5,
            step=0.01,
            description="Minimum opacity to print white"
        ),
        # Preview
        FilterParameter(
            name="preview_mode",
            label="Preview Mode",
            param_type="choice",
            default="composite",
            choices=["composite", "white_only", "channels", "fabric_sim"],
            description="Preview mode"
        ),
        FilterParameter(
            name="fabric_color_r",
            label="Fabric R",
            param_type="float",
            default=0.1,
            min_value=0.0,
            max_value=1.0,
            step=0.01,
            description="Fabric simulation color (Red)"
        ),
        FilterParameter(
            name="fabric_color_g",
            label="Fabric G",
            param_type="float",
            default=0.1,
            min_value=0.0,
            max_value=1.0,
            step=0.01,
            description="Fabric simulation color (Green)"
        ),
        FilterParameter(
            name="fabric_color_b",
            label="Fabric B",
            param_type="float",
            default=0.1,
            min_value=0.0,
            max_value=1.0,
            step=0.01,
            description="Fabric simulation color (Blue)"
        ),
    ]

    def __init__(self, **kwargs):
        super().__init__(**kwargs)

    def _mm_to_px(self, mm: float, dpi: int) -> int:
        """Convert mm to pixels at given DPI."""
        return int(round(mm * dpi / 25.4))

    def _apply_choke_spread(self, alpha: np.ndarray, choke_px: int, spread_px: int) -> np.ndarray:
        """Apply choke (erosion) and spread (dilation) to alpha mask."""
        mask = alpha > 0.5
        
        if choke_px > 0:
            # Choke: erode the mask
            structure = np.ones((choke_px * 2 + 1, choke_px * 2 + 1), dtype=bool)
            mask = binary_erosion(mask, structure=structure)
        
        if spread_px > 0:
            # Spread: dilate the mask
            structure = np.ones((spread_px * 2 + 1, spread_px * 2 + 1), dtype=bool)
            mask = binary_dilation(mask, structure=structure)
        
        # Convert back to float with feathering
        result = mask.astype(np.float32)
        if choke_px > 0 or spread_px > 0:
            # Apply slight gaussian blur for feathering
            feather = max(choke_px, spread_px) * 0.5
            if feather > 0:
                result = gaussian_filter(result, sigma=feather)
        
        return np.clip(result, 0, 1)

    def _apply_density_curve(self, alpha: np.ndarray, curve: List[List[float]]) -> np.ndarray:
        """Apply density curve to alpha."""
        if not curve or len(curve) < 2:
            return alpha
        x_vals = [p[0] for p in curve]
        y_vals = [p[1] for p in curve]
        return np.interp(alpha, x_vals, y_vals)

    def process(self, image: np.ndarray) -> np.ndarray:
        """Generate white ink channels."""
        if not self.enabled:
            return image
        
        image = normalize_image(image)
        if image.shape[2] > 4:
            # Input already carries white channels (e.g. from an earlier White Ink
            # filter): recompute from the RGBA part only.
            image = image[:, :, :4]
        h, w, c = image.shape

        # Get alpha channel (or create from RGB luminance)
        if c == 4:
            alpha = image[:, :, 3].copy()
        else:
            # Create alpha from luminance
            alpha = (0.2126 * image[:, :, 0] + 
                    0.7152 * image[:, :, 1] + 
                    0.0722 * image[:, :, 2])
        
        dpi = self._params.get("dpi", 300)
        preview_mode = self._params.get("preview_mode", "composite")
        
        # Generate W1 channel
        w1_alpha = None
        if self._params.get("w1_enabled", True):
            w1_mode = self._params.get("w1_mode", "invaginate")
            w1_choke_px = self._mm_to_px(self._params.get("w1_choke_mm", 0.2), dpi)
            w1_spread_px = self._mm_to_px(self._params.get("w1_spread_mm", 0.0), dpi)
            
            if w1_mode == "invaginate":
                w1_alpha = self._apply_choke_spread(alpha, w1_choke_px, 0)
            elif w1_mode == "extend":
                w1_alpha = self._apply_choke_spread(alpha, 0, w1_spread_px)
            else:
                w1_alpha = alpha.copy()
        
        # Generate W2 channel
        w2_alpha = None
        if self._params.get("w2_enabled", True):
            w2_mode = self._params.get("w2_mode", "extend")
            w2_choke_px = self._mm_to_px(self._params.get("w2_choke_mm", 0.0), dpi)
            w2_spread_px = self._mm_to_px(self._params.get("w2_spread_mm", 0.2), dpi)
            
            if w2_mode == "invaginate":
                w2_alpha = self._apply_choke_spread(alpha, w2_choke_px, 0)
            elif w2_mode == "extend":
                w2_alpha = self._apply_choke_spread(alpha, 0, w2_spread_px)
            else:
                w2_alpha = alpha.copy()
        
        # Combine W1 and W2 (use maximum)
        if w1_alpha is not None and w2_alpha is not None:
            white_alpha = np.maximum(w1_alpha, w2_alpha)
        elif w1_alpha is not None:
            white_alpha = w1_alpha
        elif w2_alpha is not None:
            white_alpha = w2_alpha
        else:
            white_alpha = alpha.copy()
        
        # Apply density curve
        density_curve = self._params.get("density_curve", [[0, 0], [1, 1]])
        white_alpha = self._apply_density_curve(white_alpha, density_curve)
        
        # Apply minimum threshold
        min_thresh = self._params.get("min_threshold", 0.05)
        white_alpha = np.where(white_alpha < min_thresh, 0, white_alpha)
        
        # Handle preview modes
        if preview_mode == "white_only":
            # Show only white channel
            result = np.zeros((h, w, 4), dtype=np.float32)
            result[:, :, 3] = white_alpha
            return result
        
        elif preview_mode == "channels":
            # Show W1, W2, and combined as RGB
            result = np.zeros((h, w, 4), dtype=np.float32)
            if w1_alpha is not None:
                result[:, :, 0] = w1_alpha  # R = W1
            if w2_alpha is not None:
                result[:, :, 1] = w2_alpha  # G = W2
            result[:, :, 2] = white_alpha   # B = Combined
            result[:, :, 3] = 1.0
            return result
        
        elif preview_mode == "fabric_sim":
            # Simulate on fabric color
            fabric_r = self._params.get("fabric_color_r", 0.1)
            fabric_g = self._params.get("fabric_color_g", 0.1)
            fabric_b = self._params.get("fabric_color_b", 0.1)
            
            result = np.zeros((h, w, 4), dtype=np.float32)
            # Fabric shows through where no ink
            result[:, :, 0] = fabric_r * (1 - white_alpha) + image[:, :, 0] * white_alpha
            result[:, :, 1] = fabric_g * (1 - white_alpha) + image[:, :, 1] * white_alpha
            result[:, :, 2] = fabric_b * (1 - white_alpha) + image[:, :, 2] * white_alpha
            result[:, :, 3] = 1.0
            return result
        
        # Default: composite - add white channels to image
        # Output: RGBA + W1 + W2 as extra channels (6 channels total)
        if c == 4:
            result = np.zeros((h, w, 6), dtype=np.float32)
            result[:, :, :4] = image
        else:
            result = np.zeros((h, w, 5), dtype=np.float32)
            result[:, :, :3] = image
            result[:, :, 3] = 1.0
        
        # Channel 4 = W1, Channel 5 = W2 (or combined if only one)
        if w1_alpha is not None:
            result[:, :, 4] = w1_alpha
        if w2_alpha is not None:
            if result.shape[2] > 5:
                result[:, :, 5] = w2_alpha
            else:
                result[:, :, 4] = np.maximum(result[:, :, 4], w2_alpha)
        
        return result

    def get_white_channels(self, image: np.ndarray) -> Tuple[Optional[np.ndarray], Optional[np.ndarray]]:
        """Extract W1 and W2 alpha channels from processed image."""
        processed = self.process(image)
        if processed.shape[2] >= 6:
            return processed[:, :, 4], processed[:, :, 5]
        elif processed.shape[2] == 5:
            return processed[:, :, 4], None
        return None, None