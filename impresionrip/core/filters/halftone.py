"""Halftone / Screening filter.

Turns tones into real dots for transparent-PNG (DTF) output: every output pixel
is either a fully opaque dot (keeping its original color) or completely empty
(alpha 0). There is no partial transparency in the result.

Each layer is one screen:
  * source   - what decides dot size: darkness, lightness, opacity, or a C/M/Y/K
               separation of the color (always multiplied by the pixel's opacity,
               so transparent areas stay empty)
  * pattern  - dot / line shape (spot function)
  * algorithm- AM (classic grid), FM (stochastic), hybrid
  * angle, frequency (LPI) at the filter's DPI, size (grain for FM / Bayer)
Several layers combine as a union: a pixel is opaque if any layer puts ink there.
"""

from __future__ import annotations
import json
import numpy as np
from dataclasses import dataclass
from typing import List, Tuple
from functools import lru_cache
from enum import Enum

from .base import Filter, FilterParameter, register_filter
from impresionrip.utils.image_utils import normalize_image


class HalftonePattern(Enum):
    """Halftone pattern types."""
    ROUND_DOTS = "round_dots"
    SQUARE_DOTS = "square_dots"
    DIAMOND_DOTS = "diamond_dots"
    LINES_H = "lines_h"
    LINES_V = "lines_v"
    LINES_D45 = "lines_d45"
    LINES_D135 = "lines_d135"
    CROSS_HATCH = "cross_hatch"
    BAYER = "bayer"
    FM_STOCHASTIC = "fm_stochastic"


class ScreeningAlgorithm(Enum):
    """Screening algorithm types."""
    AM = "am"  # Amplitude Modulation (dot size varies on a fixed grid)
    FM = "fm"  # Frequency Modulation (stochastic, dot count varies)
    HYBRID = "hybrid"  # AM grid with stochastic jitter
    ERROR_DIFFUSION = "error_diffusion"  # currently rendered with the FM screen


# What a layer screens. Old projects used channel letters; map them here.
SOURCES = ["darkness", "lightness", "opacity", "C", "M", "Y", "K"]
_LEGACY_SOURCE = {"all": "opacity", "A": "opacity", "W": "opacity", "R": "C", "G": "M", "B": "Y"}


def _normalize_source(value: str) -> str:
    if value in SOURCES:
        return value
    if value in _LEGACY_SOURCE:
        return _LEGACY_SOURCE[value]
    if value.upper() in ("C", "M", "Y", "K"):
        return value.upper()
    if value.lower() in SOURCES:
        return value.lower()
    return "darkness"


@dataclass
class HalftoneLayer:
    """A single halftone screen with its own dot and tone settings."""
    pattern: HalftonePattern = HalftonePattern.ROUND_DOTS
    algorithm: ScreeningAlgorithm = ScreeningAlgorithm.AM
    angle: float = 45.0  # degrees
    size: float = 2.0  # grain size in px (FM / Bayer)
    frequency: float = 45.0  # LPI at the filter DPI (dot spacing px = DPI / LPI)
    channel: str = "darkness"  # source, see SOURCES
    enabled: bool = True
    threshold_curve: List[List[float]] = None  # tone curve [[in, out], ...] 0-1
    # --- dot size controls (percent of a cell's area)
    dot_scale: float = 100.0  # % - makes every dot bigger/smaller
    min_dot: float = 3.0  # % - smaller dots are dropped (nothing printed)
    max_dot: float = 100.0  # % - dots never grow past this (keeps gaps open)
    solid_above: float = 97.0  # % - at/above this the area prints solid
    # --- shape / position
    stretch: float = 1.0  # >1 = oval dots (along the screen angle)
    offset_x: float = 0.0  # px - shift the dot grid
    offset_y: float = 0.0
    # --- tone
    contrast: float = 0.0  # -1..1
    midtones: float = 0.0  # -1..1 (+ = bigger dots in mid tones)
    invert_tone: bool = False  # big dots where they would be small

    def __post_init__(self):
        if self.threshold_curve is None:
            self.threshold_curve = [[0, 0], [1, 1]]
        self.channel = _normalize_source(str(self.channel))

    def to_dict(self) -> dict:
        return {"pattern": self.pattern.value, "algorithm": self.algorithm.value,
                "angle": float(self.angle), "size": float(self.size),
                "frequency": float(self.frequency), "channel": self.channel,
                "enabled": bool(self.enabled), "threshold_curve": self.threshold_curve,
                "dot_scale": float(self.dot_scale), "min_dot": float(self.min_dot),
                "max_dot": float(self.max_dot), "solid_above": float(self.solid_above),
                "stretch": float(self.stretch), "offset_x": float(self.offset_x),
                "offset_y": float(self.offset_y), "contrast": float(self.contrast),
                "midtones": float(self.midtones), "invert_tone": bool(self.invert_tone)}

    @classmethod
    def from_dict(cls, l: dict) -> "HalftoneLayer":
        d = cls()
        return cls(pattern=HalftonePattern(l.get("pattern", "round_dots")),
                   algorithm=ScreeningAlgorithm(l.get("algorithm", "am")),
                   angle=float(l.get("angle", 45.0)), size=float(l.get("size", 2.0)),
                   frequency=float(l.get("frequency", 45.0)),
                   channel=l.get("channel", "darkness"), enabled=bool(l.get("enabled", True)),
                   threshold_curve=l.get("threshold_curve", [[0, 0], [1, 1]]),
                   **{k: type(getattr(d, k))(l.get(k, getattr(d, k))) for k in
                      ("dot_scale", "min_dot", "max_dot", "solid_above", "stretch",
                       "offset_x", "offset_y", "contrast", "midtones", "invert_tone")})

    def spacing_px(self, dpi: float) -> float:
        """Distance between dot centers in pixels."""
        return max(2.0, dpi / max(self.frequency, 1e-3))


# Quick settings for the panel: spacing px and dot limits
HALFTONE_PRESETS = {
    "Fine": dict(spacing=5.0, min_dot=3.0, max_dot=100.0, solid_above=97.0, dot_scale=100.0),
    "Medium": dict(spacing=8.0, min_dot=4.0, max_dot=100.0, solid_above=96.0, dot_scale=100.0),
    "Coarse": dict(spacing=12.0, min_dot=5.0, max_dot=95.0, solid_above=95.0, dot_scale=100.0),
    "Vintage / distressed": dict(spacing=16.0, min_dot=8.0, max_dot=80.0, solid_above=100.0,
                                 dot_scale=90.0),
}


# Spot functions on a unit cell (u, v in [-0.5, 0.5)); lower value = inked first.
_SPOT = {
    HalftonePattern.ROUND_DOTS: lambda u, v: u * u + v * v,
    HalftonePattern.SQUARE_DOTS: lambda u, v: np.maximum(np.abs(u), np.abs(v)),
    HalftonePattern.DIAMOND_DOTS: lambda u, v: np.abs(u) + np.abs(v),
    HalftonePattern.LINES_H: lambda u, v: np.abs(v),
    HalftonePattern.LINES_V: lambda u, v: np.abs(u),
    HalftonePattern.LINES_D45: lambda u, v: np.abs(((u + v + 0.5) % 1.0) - 0.5),
    HalftonePattern.LINES_D135: lambda u, v: np.abs(((u - v + 0.5) % 1.0) - 0.5),
    HalftonePattern.CROSS_HATCH: lambda u, v: np.minimum(np.abs(u), np.abs(v)),
}

_BAYER8 = np.array([
    [0, 32, 8, 40, 2, 34, 10, 42], [48, 16, 56, 24, 50, 18, 58, 26],
    [12, 44, 4, 36, 14, 46, 6, 38], [60, 28, 52, 20, 62, 30, 54, 22],
    [3, 35, 11, 43, 1, 33, 9, 41], [51, 19, 59, 27, 49, 17, 57, 25],
    [15, 47, 7, 39, 13, 45, 5, 37], [63, 31, 55, 23, 61, 29, 53, 21],
], dtype=np.float32)


_DOT_PATTERNS = (HalftonePattern.ROUND_DOTS, HalftonePattern.SQUARE_DOTS,
                 HalftonePattern.DIAMOND_DOTS)


def _spot(pattern: HalftonePattern, u: np.ndarray, v: np.ndarray, stretch: float) -> np.ndarray:
    if pattern in _DOT_PATTERNS and abs(stretch - 1.0) > 1e-3:
        s = np.sqrt(stretch)
        u, v = u / s, v * s  # oval: long axis along the screen angle
    return _SPOT[pattern](u, v)


@lru_cache(maxsize=64)
def _threshold_lut(pattern: HalftonePattern, stretch: float) -> np.ndarray:
    n = 512
    g = (np.arange(n, dtype=np.float32) + 0.5) / n - 0.5
    uu, vv = np.meshgrid(g, g)
    return np.sort(_spot(pattern, uu, vv, stretch).ravel())


def _rank_uniform(values: np.ndarray) -> np.ndarray:
    """Replace values by their rank, scaled to (0, 1): a uniform threshold map."""
    flat = values.ravel()
    ranks = np.empty(flat.size, dtype=np.float32)
    ranks[np.argsort(flat, kind="stable")] = np.arange(flat.size, dtype=np.float32)
    return ((ranks + 0.5) / flat.size).reshape(values.shape)


def _spot_to_threshold(pattern: HalftonePattern, stretch: float = 1.0):
    """Map spot values to a threshold 0-1 equal to the inked area fraction, so a
    coverage of 30% gives exactly 30% ink in every cell (for any shape/stretch)."""
    samples = _threshold_lut(pattern, round(float(stretch), 3))

    def to_threshold(spot: np.ndarray) -> np.ndarray:
        return (np.searchsorted(samples, spot.ravel()).reshape(spot.shape) / samples.size
                ).astype(np.float32)
    return to_threshold


@register_filter
class HalftoneFilter(Filter):
    """Halftone filter producing binary (dot / empty) output."""

    FILTER_TYPE = "halftone"
    DISPLAY_NAME = "Halftone / Screening"
    DESCRIPTION = ("Converts tones into dots. Every pixel becomes a solid dot or fully "
                   "transparent - no partial transparency in the exported PNG.")

    PARAMETERS = [
        FilterParameter(name="layers_json", label="Layers", param_type="json", default="[]",
                        description="JSON serialized halftone layers"),
        FilterParameter(name="dpi", label="Print DPI", param_type="int", default=300,
                        min_value=72, max_value=1440,
                        description="Resolution the image will be printed at; sets how many "
                                    "pixels one halftone cell is (DPI / LPI)"),
        FilterParameter(name="global_angle", label="Extra Angle", param_type="float", default=0.0,
                        min_value=0.0, max_value=360.0, step=1.0,
                        description="Rotation added to every layer's angle"),
        FilterParameter(name="invert", label="Invert", param_type="bool", default=False,
                        description="Swap dots and gaps"),
    ]

    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        self._layers: List[HalftoneLayer] = []
        try:
            self._layers = [HalftoneLayer.from_dict(l)
                            for l in json.loads(self._params.get("layers_json", "[]"))]
        except Exception:
            self._layers = []
        if not self._layers:
            self._layers = [HalftoneLayer()]
        self._update_layers_json()

    # ---------------------------------------------------------------- layers
    def _update_layers_json(self) -> None:
        self._params["layers_json"] = json.dumps([l.to_dict() for l in self._layers])

    def add_layer(self, layer: HalftoneLayer) -> None:
        self._layers.append(layer)
        self._update_layers_json()

    def remove_layer(self, index: int) -> bool:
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

    # ---------------------------------------------------------------- processing
    @staticmethod
    def _source(image: np.ndarray, source: str) -> np.ndarray:
        """Tone 0-1 per pixel for a source (before opacity)."""
        rgb = image[:, :, :3]
        lum = 0.2126 * rgb[:, :, 0] + 0.7152 * rgb[:, :, 1] + 0.0722 * rgb[:, :, 2]
        if source == "opacity":
            cov = np.ones_like(lum)
        elif source == "lightness":
            cov = lum
        elif source == "darkness":
            cov = 1.0 - lum
        else:
            k = 1.0 - rgb.max(axis=2)
            if source == "K":
                cov = k
            else:
                ch = {"C": 0, "M": 1, "Y": 2}[source]
                cov = (1.0 - rgb[:, :, ch] - k) / np.maximum(1.0 - k, 1e-4)
        return np.clip(cov, 0.0, 1.0).astype(np.float32)

    @classmethod
    def _coverage(cls, image: np.ndarray, source: str) -> np.ndarray:
        """Ink coverage 0-1 per pixel for a source (times opacity)."""
        alpha = image[:, :, 3] if image.shape[2] >= 4 else np.ones(image.shape[:2], np.float32)
        return cls._source(image, source) * alpha

    @staticmethod
    def tone_adjust(t: np.ndarray, layer: HalftoneLayer) -> np.ndarray:
        """Apply the screen's tone controls to a 0-1 tone (dot size before limits)."""
        t = np.asarray(t, dtype=np.float32)
        curve = layer.threshold_curve or [[0, 0], [1, 1]]
        if len(curve) >= 2 and curve != [[0, 0], [1, 1]]:
            t = np.interp(t, [p[0] for p in curve], [p[1] for p in curve]).astype(np.float32)
        if layer.invert_tone:
            t = 1.0 - t
        c = float(np.clip(layer.contrast, -0.95, 0.95))
        if abs(c) > 1e-4:
            slope = np.tan((c + 1.0) * np.pi / 4.0)  # 0 -> 1, +1 -> steep, -1 -> flat
            t = (t - 0.5) * slope + 0.5
        t = np.clip(t, 0.0, 1.0)
        m = float(np.clip(layer.midtones, -1.0, 1.0))
        if abs(m) > 1e-4:
            t = t ** (2.0 ** (-1.5 * m))  # + = bigger dots in mid tones
        t = t * (max(layer.dot_scale, 0.0) / 100.0)
        return np.clip(t, 0.0, 1.0).astype(np.float32)

    @staticmethod
    def apply_dot_limits(cov: np.ndarray, layer: HalftoneLayer) -> np.ndarray:
        """Min dot (drop tiny dots), solid above, max dot (cap dot size)."""
        min_dot = max(layer.min_dot, 0.0) / 100.0
        solid = max(layer.solid_above, 0.0) / 100.0
        max_dot = float(np.clip(layer.max_dot / 100.0, 0.0, 1.0))
        out = np.minimum(cov, max_dot)
        out = np.where(cov < min_dot, 0.0, out)
        out = np.where((cov >= solid) & (solid < 1.0 + 1e-6) & (cov > 0), 1.0, out)
        return out.astype(np.float32)

    def _threshold_map(self, layer: HalftoneLayer, h: int, w: int) -> np.ndarray:
        """Threshold 0-1 per pixel: ink where coverage > threshold."""
        dpi = float(self._params.get("dpi", 300))
        cell = layer.spacing_px(dpi)
        angle = np.deg2rad(layer.angle + float(self._params.get("global_angle", 0.0)))
        yi, xi = np.mgrid[0:h, 0:w]
        # Sample at pixel centers (symmetric cells when the grid lines up with pixels)
        x = xi.astype(np.float32) + 0.5 - float(layer.offset_x)
        y = yi.astype(np.float32) + 0.5 - float(layer.offset_y)
        xr = x * np.cos(angle) + y * np.sin(angle)
        yr = -x * np.sin(angle) + y * np.cos(angle)

        algorithm = layer.algorithm
        pattern = layer.pattern
        if pattern == HalftonePattern.FM_STOCHASTIC or algorithm in (
                ScreeningAlgorithm.FM, ScreeningAlgorithm.ERROR_DIFFUSION):
            return self._fm_map(h, w, layer.size)
        if pattern == HalftonePattern.BAYER:
            grain = max(1.0, layer.size)
            bx = (np.floor(xr / grain) % 8).astype(np.int32)
            by = (np.floor(yr / grain) % 8).astype(np.int32)
            return (_BAYER8[by, bx] + 0.5) / 64.0

        u = (xr / cell) % 1.0 - 0.5
        v = (yr / cell) % 1.0 - 0.5
        stretch = max(0.2, float(layer.stretch))
        t = _spot_to_threshold(pattern, stretch)(_spot(pattern, u, v, stretch))
        # Rank-normalize: when the grid lines up with the pixels a cell only has a few
        # distinct distances (e.g. 2 for 4 px lines), so dots could only grow in big
        # steps. Ordering pixels by spot value, ties broken by an ordered dither, makes
        # N% coverage turn on exactly N% of the pixels at any angle / spacing.
        tie = (_BAYER8[yi % 8, xi % 8] + 0.5) / 64.0
        t = _rank_uniform(t + tie.astype(np.float32) * 1e-5)
        if algorithm == ScreeningAlgorithm.HYBRID:
            t = np.clip(t + (self._fm_map(h, w, 1.0) - 0.5) * 0.15, 0.0, 1.0)
        return t

    @staticmethod
    def _fm_map(h: int, w: int, grain: float) -> np.ndarray:
        """Stochastic threshold map, uniformly distributed 0-1 (deterministic)."""
        from scipy.ndimage import gaussian_filter
        rng = np.random.default_rng(42)
        noise = rng.random((h, w), dtype=np.float32)
        if grain > 1.0:
            # Cluster the noise: high-pass to keep it blue-ish, then low-pass to grain size
            noise = noise - gaussian_filter(noise, sigma=grain * 2)
            noise = gaussian_filter(noise, sigma=grain / 2)
        # Rank-normalize so coverage maps to exact ink fraction
        return _rank_uniform(noise)

    def ramp_preview(self, layer: HalftoneLayer, w: int = 360, h: int = 44) -> np.ndarray:
        """Boolean ink mask for a 0 -> 100% tone ramp with this screen's settings
        (actual pixel size) - used by the UIs to show what the dots look like."""
        t = np.repeat(np.linspace(0.0, 1.0, w, dtype=np.float32)[None, :], h, axis=0)
        cov = self.apply_dot_limits(self.tone_adjust(t, layer), layer)
        ink = cov > self._threshold_map(layer, h, w)
        if self._params.get("invert", False):
            ink = ~ink
        return ink

    def layer_coverage(self, image: np.ndarray, layer: HalftoneLayer) -> np.ndarray:
        """Final coverage per pixel for one screen: tone -> opacity -> dot limits."""
        alpha = image[:, :, 3] if image.shape[2] >= 4 else np.ones(image.shape[:2], np.float32)
        tone = self.tone_adjust(self._source(image, layer.channel), layer)
        return self.apply_dot_limits(tone * alpha, layer)

    def compute_ink(self, image: np.ndarray) -> np.ndarray:
        """Boolean ink mask (True = dot) for the whole layer stack."""
        h, w = image.shape[:2]
        ink = np.zeros((h, w), dtype=bool)
        for layer in self._layers:
            if not layer.enabled:
                continue
            cov = self.layer_coverage(image, layer)
            if not cov.any():
                continue
            ink |= cov > self._threshold_map(layer, h, w)
        if self._params.get("invert", False):
            alpha = image[:, :, 3] if image.shape[2] >= 4 else np.ones((h, w), np.float32)
            ink = ~ink & (alpha > 0.0)
        return ink

    def process(self, image: np.ndarray) -> np.ndarray:
        """Apply halftone screening: dots keep their color, everything else is empty."""
        if not self.enabled or not any(l.enabled for l in self._layers):
            return image
        image = normalize_image(image)
        if image.shape[2] == 3:
            image = np.concatenate([image, np.ones(image.shape[:2] + (1,), np.float32)], axis=2)
        result = image.astype(np.float32, copy=True)
        ink = self.compute_ink(image)
        result[:, :, 3] = ink.astype(np.float32)
        result[~ink] = 0.0  # empty pixels carry no color or extra ink (W1/W2...)
        return result

    # ---------------------------------------------------------------- serialization
    def serialize(self) -> dict:
        data = super().serialize()
        data["layers"] = [l.to_dict() for l in self._layers]
        return data

    @classmethod
    def deserialize(cls, data: dict) -> 'HalftoneFilter':
        # Don't mutate `data` - undo history re-uses these dicts
        filter_obj = cls(**data.get("params", {}))
        filter_obj.enabled = data.get("enabled", True)
        if data.get("layers"):
            filter_obj._layers = [HalftoneLayer.from_dict(l) for l in data["layers"]]
            filter_obj._update_layers_json()
        return filter_obj
