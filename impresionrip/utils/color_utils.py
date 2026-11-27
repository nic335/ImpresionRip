"""Color space utilities and ICC profile handling."""

from __future__ import annotations
import numpy as np
from typing import Optional, Tuple, Dict, Any, List
from dataclasses import dataclass
from pathlib import Path


@dataclass
class ICCProfile:
    """ICC Profile wrapper."""
    name: str
    description: str
    data: bytes
    color_space: str  # 'RGB', 'CMYK', 'Gray', 'Lab'
    profile_class: str  # 'input', 'display', 'output', 'devicelink'
    

class ColorManager:
    """Manages color profiles and conversions."""
    
    def __init__(self):
        self._profiles: Dict[str, ICCProfile] = {}
        self._transform_cache: Dict[Tuple[str, str, str], Any] = {}
        self._input_profile: Optional[str] = None
        self._monitor_profile: Optional[str] = None
        self._output_profile: Optional[str] = None
        self._rendering_intent: str = "perceptual"
        self._soft_proof: bool = False
        self._gamut_warning: bool = False
        
    def load_profile(self, path: str, name: Optional[str] = None) -> bool:
        """Load an ICC profile from file."""
        try:
            from colour.io import read_icc_profile
            profile = read_icc_profile(path)
            profile_name = name or Path(path).stem
            # Store profile data
            with open(path, 'rb') as f:
                data = f.read()
            self._profiles[profile_name] = ICCProfile(
                name=profile_name,
                description=getattr(profile, 'description', profile_name),
                data=data,
                color_space=getattr(profile, 'color_space', 'RGB'),
                profile_class=getattr(profile, 'profile_class', 'output'),
            )
            return True
        except Exception as e:
            print(f"Error loading ICC profile: {e}")
            return False
    
    def get_profile_names(self) -> List[str]:
        """Get list of loaded profile names."""
        return list(self._profiles.keys())
    
    def set_profiles(self, input_profile: str = "", monitor_profile: str = "", 
                     output_profile: str = "") -> None:
        """Set active profiles."""
        if input_profile:
            self._input_profile = input_profile
        if monitor_profile:
            self._monitor_profile = monitor_profile
        if output_profile:
            self._output_profile = output_profile
    
    def set_rendering_intent(self, intent: str) -> None:
        """Set rendering intent."""
        valid_intents = ["perceptual", "relative_colorimetric", "absolute_colorimetric", "saturation"]
        if intent in valid_intents:
            self._rendering_intent = intent
    
    def set_soft_proof(self, enabled: bool, gamut_warning: bool = False) -> None:
        """Enable/disable soft proofing."""
        self._soft_proof = enabled
        self._gamut_warning = gamut_warning
    
    def convert(self, image: np.ndarray, src_profile: str, dst_profile: str, 
                intent: Optional[str] = None) -> np.ndarray:
        """Convert image between color spaces using ICC profiles."""
        # Placeholder - would use colour-science or littlecms
        # For now, return unchanged
        return image
    
    def soft_proof_image(self, image: np.ndarray) -> Tuple[np.ndarray, Optional[np.ndarray]]:
        """
        Apply soft proofing to image.
        Returns (proofed_image, gamut_mask) where gamut_mask shows out-of-gamut pixels.
        """
        if not self._soft_proof or not self._output_profile:
            return image, None
        
        # Placeholder implementation
        proofed = image.copy()
        gamut_mask = None
        
        if self._gamut_warning:
            # Create a mask for out-of-gamut colors (simplified)
            gamut_mask = np.zeros(image.shape[:2], dtype=bool)
        
        return proofed, gamut_mask


def srgb_to_linear(rgb: np.ndarray) -> np.ndarray:
    """Convert sRGB to linear RGB."""
    rgb = np.clip(rgb, 0, 1)
    linear = np.where(rgb <= 0.04045, rgb / 12.92, ((rgb + 0.055) / 1.055) ** 2.4)
    return linear


def linear_to_srgb(linear: np.ndarray) -> np.ndarray:
    """Convert linear RGB to sRGB."""
    linear = np.clip(linear, 0, 1)
    rgb = np.where(linear <= 0.0031308, linear * 12.92, 1.055 * (linear ** (1/2.4)) - 0.055)
    return rgb


def rgb_to_xyz(rgb: np.ndarray, illuminant: str = "D65") -> np.ndarray:
    """Convert linear RGB to XYZ (sRGB primaries)."""
    # sRGB to XYZ matrix (D65)
    M = np.array([
        [0.4124564, 0.3575761, 0.1804375],
        [0.2126729, 0.7151522, 0.0721750],
        [0.0193339, 0.1191920, 0.9503041],
    ])
    return rgb @ M.T


def xyz_to_rgb(xyz: np.ndarray, illuminant: str = "D65") -> np.ndarray:
    """Convert XYZ to linear RGB (sRGB primaries)."""
    M_inv = np.array([
        [3.2404542, -1.5371385, -0.4985314],
        [-0.9692660, 1.8760108, 0.0415560],
        [0.0556434, -0.2040259, 1.0572252],
    ])
    return xyz @ M_inv.T


def xyz_to_lab(xyz: np.ndarray, white_point: Optional[np.ndarray] = None) -> np.ndarray:
    """Convert XYZ to CIE Lab."""
    if white_point is None:
        white_point = np.array([0.95047, 1.00000, 1.08883])  # D65
    
    xyz_n = xyz / white_point
    epsilon = 0.008856
    kappa = 903.3
    
    f = np.where(xyz_n > epsilon, np.cbrt(xyz_n), (kappa * xyz_n + 16) / 116)
    
    L = 116 * f[:, :, 1] - 16
    a = 500 * (f[:, :, 0] - f[:, :, 1])
    b = 200 * (f[:, :, 1] - f[:, :, 2])
    
    return np.stack([L, a, b], axis=-1)


def lab_to_xyz(lab: np.ndarray, white_point: Optional[np.ndarray] = None) -> np.ndarray:
    """Convert CIE Lab to XYZ."""
    if white_point is None:
        white_point = np.array([0.95047, 1.00000, 1.08883])
    
    L, a, b = lab[:, :, 0], lab[:, :, 1], lab[:, :, 2]
    
    fy = (L + 16) / 116
    fx = fy + a / 500
    fz = fy - b / 200
    
    epsilon = 0.008856
    
    def finv(f):
        return np.where(f**3 > epsilon, f**3, (116 * f - 16) / 903.3)
    
    xyz_n = np.stack([finv(fx), finv(fy), finv(fz)], axis=-1)
    return xyz_n * white_point


def delta_e_cie76(lab1: np.ndarray, lab2: np.ndarray) -> np.ndarray:
    """Calculate Delta-E (CIE76) between two Lab images."""
    return np.sqrt(np.sum((lab1 - lab2) ** 2, axis=-1))


def delta_e_ciede2000(lab1: np.ndarray, lab2: np.ndarray) -> np.ndarray:
    """Calculate Delta-E (CIEDE2000) - more accurate but slower."""
    # Simplified implementation - use colour-science for production
    return delta_e_cie76(lab1, lab2)


def create_gamut_warning_overlay(image: np.ndarray, 
                                 gamut_mask: np.ndarray,
                                 warning_color: Tuple[float, float, float, float] = (1, 0, 0, 0.5)) -> np.ndarray:
    """Create overlay showing out-of-gamut colors."""
    overlay = image.copy()
    overlay[gamut_mask] = warning_color
    return overlay


# Global color manager instance
color_manager = ColorManager()