"""Filter package - register all filters."""

from .base import Filter, FilterChain, FilterParameter, register_filter, FILTER_REGISTRY
from .color_transparency import ColorTransparencyFilter
from .halftone import HalftoneFilter, HalftonePattern, ScreeningAlgorithm, HalftoneLayer
from .white_ink import WhiteInkFilter
from .sharpening import SharpeningFilter
from .noise_reduction import NoiseReductionFilter
from .ink_limiting import InkLimitingFilter, LinearizationFilter
from .edit import EditFilter

# Register filters
register_filter(ColorTransparencyFilter)
register_filter(HalftoneFilter)
register_filter(WhiteInkFilter)
register_filter(SharpeningFilter)
register_filter(NoiseReductionFilter)
register_filter(InkLimitingFilter)
register_filter(LinearizationFilter)
register_filter(EditFilter)

__all__ = [
    "Filter",
    "FilterChain",
    "FilterParameter",
    "register_filter",
    "FILTER_REGISTRY",
    "ColorTransparencyFilter",
    "HalftoneFilter",
    "HalftonePattern",
    "ScreeningAlgorithm",
    "HalftoneLayer",
    "WhiteInkFilter",
    "SharpeningFilter",
    "NoiseReductionFilter",
    "InkLimitingFilter",
    "LinearizationFilter",
    "EditFilter",
]