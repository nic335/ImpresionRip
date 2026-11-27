"""Sharpening filter - Unsharp Mask and edge-aware sharpening."""

from __future__ import annotations
import numpy as np
from scipy.ndimage import gaussian_filter, maximum_filter, minimum_filter

from .base import Filter, FilterParameter, register_filter
from impresionrip.utils.image_utils import normalize_image


@register_filter
class SharpeningFilter(Filter):
    """Unsharp mask and edge-aware sharpening filter."""
    
    FILTER_TYPE = "sharpening"
    DISPLAY_NAME = "Sharpening"
    DESCRIPTION = "Unsharp mask with edge-aware option to enhance detail without halos"
    
    PARAMETERS = [
        FilterParameter(
            name="amount",
            label="Amount",
            param_type="float",
            default=1.0,
            min_value=0.0,
            max_value=5.0,
            step=0.1,
            description="Sharpening strength"
        ),
        FilterParameter(
            name="radius",
            label="Radius",
            param_type="float",
            default=1.0,
            min_value=0.1,
            max_value=10.0,
            step=0.1,
            description="Blur radius for unsharp mask"
        ),
        FilterParameter(
            name="threshold",
            label="Threshold",
            param_type="float",
            default=0.0,
            min_value=0.0,
            max_value=0.5,
            step=0.01,
            description="Minimum edge contrast to sharpen"
        ),
        FilterParameter(
            name="edge_aware",
            label="Edge Aware",
            param_type="bool",
            default=True,
            description="Preserve smooth areas, only sharpen edges"
        ),
        FilterParameter(
            name="per_channel",
            label="Per Channel",
            param_type="bool",
            default=False,
            description="Sharpen each RGB channel independently"
        ),
    ]

    def __init__(self, **kwargs):
        super().__init__(**kwargs)

    def process(self, image: np.ndarray) -> np.ndarray:
        if not self.enabled:
            return image
        
        image = normalize_image(image)
        amount = self._params.get("amount", 1.0)
        radius = self._params.get("radius", 1.0)
        threshold = self._params.get("threshold", 0.0)
        edge_aware = self._params.get("edge_aware", True)
        per_channel = self._params.get("per_channel", False)
        
        if amount == 0:
            return image
        
        h, w, c = image.shape
        result = image.copy()
        
        channels_to_process = range(c) if per_channel else [0, 1, 2]  # RGB only
        
        for ch in channels_to_process:
            if ch >= c:
                continue
                
            channel = image[:, :, ch]
            
            # Create blurred version
            blurred = gaussian_filter(channel, sigma=radius)
            
            # Calculate unsharp mask
            sharpened = channel + amount * (channel - blurred)
            
            if edge_aware:
                # Edge-aware: only sharpen where there's significant detail
                # Use local contrast as edge indicator
                local_max = maximum_filter(channel, size=int(radius*2+1))
                local_min = minimum_filter(channel, size=int(radius*2+1))
                local_contrast = local_max - local_min
                
                # Create edge mask
                edge_mask = local_contrast > threshold
                
                # Also consider gradient magnitude
                from scipy.ndimage import sobel
                grad_x = sobel(channel, axis=1)
                grad_y = sobel(channel, axis=0)
                gradient = np.sqrt(grad_x**2 + grad_y**2)
                edge_mask = edge_mask | (gradient > threshold)
                
                # Smooth edge mask
                edge_mask = gaussian_filter(edge_mask.astype(np.float32), sigma=radius/2)
                edge_mask = np.clip(edge_mask, 0, 1)
                
                # Blend sharpened with original based on edge mask
                result[:, :, ch] = channel * (1 - edge_mask) + sharpened * edge_mask
            else:
                # Simple threshold
                diff = np.abs(channel - blurred)
                mask = diff > threshold
                result[:, :, ch] = np.where(mask, sharpened, channel)
        
        # Clip to valid range
        result = np.clip(result, 0, 1)
        
        return result