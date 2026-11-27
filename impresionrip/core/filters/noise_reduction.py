"""Noise reduction filter - bilateral and non-local means."""

from __future__ import annotations
import numpy as np
from scipy.ndimage import gaussian_filter

from .base import Filter, FilterParameter, register_filter
from impresionrip.utils.image_utils import normalize_image


@register_filter
class NoiseReductionFilter(Filter):
    """Noise reduction using bilateral filter or NLM."""
    
    FILTER_TYPE = "noise_reduction"
    DISPLAY_NAME = "Noise Reduction"
    DESCRIPTION = "Reduce noise while preserving edges (bilateral filter or non-local means)"
    
    PARAMETERS = [
        FilterParameter(
            name="method",
            label="Method",
            param_type="choice",
            default="bilateral",
            choices=["bilateral", "nlm", "gaussian"],
            description="Noise reduction algorithm"
        ),
        FilterParameter(
            name="strength",
            label="Strength",
            param_type="float",
            default=0.5,
            min_value=0.0,
            max_value=2.0,
            step=0.05,
            description="Overall noise reduction strength"
        ),
        FilterParameter(
            name="spatial_sigma",
            label="Spatial Sigma",
            param_type="float",
            default=5.0,
            min_value=0.5,
            max_value=20.0,
            step=0.5,
            description="Spatial extent of filtering (pixels)"
        ),
        FilterParameter(
            name="color_sigma",
            label="Color Sigma",
            param_type="float",
            default=0.1,
            min_value=0.01,
            max_value=1.0,
            step=0.01,
            description="Color similarity threshold (0-1)"
        ),
        FilterParameter(
            name="separate_luma_chroma",
            label="Separate Luma/Chroma",
            param_type="bool",
            default=True,
            description="Apply different strengths to luminance vs chrominance"
        ),
        FilterParameter(
            name="chroma_strength",
            label="Chroma Strength",
            param_type="float",
            default=1.0,
            min_value=0.0,
            max_value=3.0,
            step=0.1,
            description="Chrominance noise reduction multiplier"
        ),
    ]

    def __init__(self, **kwargs):
        super().__init__(**kwargs)

    def _rgb_to_ycbcr(self, rgb: np.ndarray) -> np.ndarray:
        """Convert RGB to YCbCr."""
        # ITU-R BT.601
        y = 0.299 * rgb[:, :, 0] + 0.587 * rgb[:, :, 1] + 0.114 * rgb[:, :, 2]
        cb = 128 - 0.168736 * rgb[:, :, 0] - 0.331264 * rgb[:, :, 1] + 0.5 * rgb[:, :, 2]
        cr = 128 + 0.5 * rgb[:, :, 0] - 0.418688 * rgb[:, :, 1] - 0.081312 * rgb[:, :, 2]
        return np.stack([y, cb, cr], axis=-1)

    def _ycbcr_to_rgb(self, ycbcr: np.ndarray) -> np.ndarray:
        """Convert YCbCr to RGB."""
        y = ycbcr[:, :, 0]
        cb = ycbcr[:, :, 1] - 128
        cr = ycbcr[:, :, 2] - 128
        
        r = y + 1.402 * cr
        g = y - 0.344136 * cb - 0.714136 * cr
        b = y + 1.772 * cb
        
        return np.stack([r, g, b], axis=-1)

    def _bilateral_filter(self, image: np.ndarray, spatial_sigma: float, 
                          color_sigma: float) -> np.ndarray:
        """Simple bilateral filter implementation."""
        # Use OpenCV if available, otherwise approximate with guided filter
        try:
            import cv2
            # Convert to uint8 for cv2
            img_8u = (np.clip(image, 0, 1) * 255).astype(np.uint8)
            filtered = cv2.bilateralFilter(img_8u, d=int(spatial_sigma*2), 
                                          sigmaColor=color_sigma*255, 
                                          sigmaSpace=spatial_sigma)
            return filtered.astype(np.float32) / 255.0
        except ImportError:
            # Fallback: guided filter approximation using gaussian
            # This is a simplified version
            return gaussian_filter(image, sigma=spatial_sigma/3)

    def _nlm_filter(self, image: np.ndarray, h: float, 
                    template_window: int = 7, search_window: int = 21) -> np.ndarray:
        """Non-local means denoising."""
        try:
            import cv2
            img_8u = (np.clip(image, 0, 1) * 255).astype(np.uint8)
            filtered = cv2.fastNlMeansDenoisingColored(
                img_8u, None, h=h*10, hColor=h*10,
                templateWindowSize=template_window,
                searchWindowSize=search_window
            )
            return filtered.astype(np.float32) / 255.0
        except ImportError:
            # Fallback to bilateral
            return self._bilateral_filter(image, 5.0, 0.1)

    def process(self, image: np.ndarray) -> np.ndarray:
        if not self.enabled:
            return image
        
        image = normalize_image(image)
        method = self._params.get("method", "bilateral")
        strength = self._params.get("strength", 0.5)
        spatial_sigma = self._params.get("spatial_sigma", 5.0)
        color_sigma = self._params.get("color_sigma", 0.1)
        separate_luma_chroma = self._params.get("separate_luma_chroma", True)
        chroma_strength = self._params.get("chroma_strength", 1.0)
        
        if strength == 0:
            return image
        
        h, w, c = image.shape
        result = image.copy()
        
        if separate_luma_chroma and c >= 3:
            # Convert to YCbCr
            ycbcr = self._rgb_to_ycbcr(image[:, :, :3])
            
            # Process luminance
            y_filtered = self._apply_method(ycbcr[:, :, 0:1], method, 
                                           strength, spatial_sigma, color_sigma)
            ycbcr[:, :, 0] = y_filtered[:, :, 0]
            
            # Process chrominance with different strength
            cb_filtered = self._apply_method(ycbcr[:, :, 1:2], method,
                                           strength * chroma_strength, 
                                           spatial_sigma * 1.5, color_sigma * 2)
            cr_filtered = self._apply_method(ycbcr[:, :, 2:3], method,
                                           strength * chroma_strength,
                                           spatial_sigma * 1.5, color_sigma * 2)
            ycbcr[:, :, 1] = cb_filtered[:, :, 0]
            ycbcr[:, :, 2] = cr_filtered[:, :, 0]
            
            # Convert back
            result[:, :, :3] = self._ycbcr_to_rgb(ycbcr)
        else:
            # Process all channels together
            result[:, :, :3] = self._apply_method(image[:, :, :3], method,
                                                 strength, spatial_sigma, color_sigma)
        
        # Preserve alpha
        if c == 4:
            result[:, :, 3] = image[:, :, 3]
        
        return np.clip(result, 0, 1)

    def _apply_method(self, image: np.ndarray, method: str, 
                      strength: float, spatial_sigma: float, color_sigma: float) -> np.ndarray:
        """Apply selected denoising method."""
        if method == "bilateral":
            return self._bilateral_filter(image, spatial_sigma, color_sigma)
        elif method == "nlm":
            return self._nlm_filter(image, strength)
        else:  # gaussian
            return gaussian_filter(image, sigma=spatial_sigma * strength)