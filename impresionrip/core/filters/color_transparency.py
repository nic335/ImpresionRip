"""Color to Transparency filter - makes selected colors transparent.

The cut is always hard: every pixel is either kept as-is or fully transparent,
there is no transparency gradient at the edge.

Matching is done in CIELAB (perceptual) space, so a tolerance behaves the same
for light and dark colors. Options:
  * per-color tolerance: how different a color may be and still be removed
  * contiguous mode: only remove regions connected to the picked points
    (or touching the image border when a color has no picked points), so the
    same color inside the design is kept - like a magic wand
  * cut edge (px): move the cut deeper into the design or keep more around it
  * clean edge color: un-mix the removed color from the outermost kept pixels
    (no white/colored halo) without changing their opacity
"""

from __future__ import annotations
import json
import numpy as np
from dataclasses import dataclass, field
from typing import List, Tuple, Optional

from .base import Filter, FilterParameter, register_filter

# Tolerance is stored 0-1 and mapped to CIELAB Delta-E 0-100
DELTA_E_SCALE = 100.0
# Width (px) of the band of kept pixels whose color is cleaned next to the cut
FRINGE_BAND_PX = 2


def _disk(r: int) -> np.ndarray:
    """Round structuring element of radius r (pixels)."""
    y, x = np.mgrid[-r:r + 1, -r:r + 1]
    return (x * x + y * y) <= r * r + r


@dataclass
class ColorTarget:
    """A single target color with tolerance settings."""
    color: Tuple[float, float, float]  # RGB 0-1
    tolerance: float = 0.1  # 0-1  (x100 = Delta-E)
    feather: float = 0.0  # unused (cut is hard); kept for project compatibility
    enabled: bool = True
    seeds: List[Tuple[float, float]] = field(default_factory=list)  # normalized (x, y) picks

    def to_dict(self) -> dict:
        return {"color": [float(c) for c in self.color], "tolerance": float(self.tolerance),
                "feather": float(self.feather), "enabled": bool(self.enabled),
                "seeds": [[float(x), float(y)] for x, y in self.seeds]}

    @classmethod
    def from_dict(cls, t: dict) -> "ColorTarget":
        return cls(color=tuple(float(c) for c in t["color"]),
                   tolerance=float(t.get("tolerance", 0.1)),
                   feather=float(t.get("feather", 0.0)),
                   enabled=bool(t.get("enabled", True)),
                   seeds=[tuple(s) for s in t.get("seeds", [])])


def rgb_to_lab(rgb: np.ndarray) -> np.ndarray:
    """sRGB (0-1, any shape ending in 3) -> CIELAB (D65)."""
    rgb = np.clip(np.asarray(rgb, dtype=np.float32), 0.0, 1.0)
    lin = np.where(rgb <= 0.04045, rgb / 12.92, ((rgb + 0.055) / 1.055) ** 2.4)
    m = np.array([[0.4124564, 0.3575761, 0.1804375],
                  [0.2126729, 0.7151522, 0.0721750],
                  [0.0193339, 0.1191920, 0.9503041]], dtype=np.float32)
    xyz = lin @ m.T
    xyz = xyz / np.array([0.95047, 1.0, 1.08883], dtype=np.float32)
    f = np.where(xyz > 0.008856, np.cbrt(xyz), (903.3 * xyz + 16.0) / 116.0)
    L = 116.0 * f[..., 1] - 16.0
    a = 500.0 * (f[..., 0] - f[..., 1])
    b = 200.0 * (f[..., 1] - f[..., 2])
    return np.stack([L, a, b], axis=-1).astype(np.float32)


def detect_background_color(image: np.ndarray, border: int = 3) -> Tuple[float, float, float]:
    """Guess the background color from the most common color along the image border."""
    h, w = image.shape[:2]
    b = max(1, min(border, h // 4, w // 4))
    strips = [image[:b, :, :3], image[-b:, :, :3], image[:, :b, :3], image[:, -b:, :3]]
    px = np.concatenate([s.reshape(-1, 3) for s in strips], axis=0)
    if image.shape[2] >= 4:
        alphas = np.concatenate([s.reshape(-1) for s in
                                 [image[:b, :, 3], image[-b:, :, 3], image[:, :b, 3], image[:, -b:, 3]]])
        if (alphas > 0.5).any():
            px = px[alphas > 0.5]
    # Quantize to find the dominant color, then average the members of that bin
    q = np.clip((px * 15).round().astype(np.int32), 0, 15)
    keys = q[:, 0] * 256 + q[:, 1] * 16 + q[:, 2]
    vals, counts = np.unique(keys, return_counts=True)
    dominant = vals[np.argmax(counts)]
    return tuple(float(v) for v in px[keys == dominant].mean(axis=0))


def sample_color(image: np.ndarray, x: int, y: int, radius: int = 1) -> Tuple[float, float, float]:
    """Average color in a (2r+1)^2 window - robust against JPEG noise / dithering."""
    h, w = image.shape[:2]
    x0, x1 = max(0, x - radius), min(w, x + radius + 1)
    y0, y1 = max(0, y - radius), min(h, y + radius + 1)
    return tuple(float(v) for v in image[y0:y1, x0:x1, :3].reshape(-1, 3).mean(axis=0))


@register_filter
class ColorTransparencyFilter(Filter):
    """Filter that makes specific colors transparent."""

    FILTER_TYPE = "color_transparency"
    DISPLAY_NAME = "Color to Transparency"
    DESCRIPTION = "Select colors to make transparent with tolerance, soft edges and halo removal"

    PARAMETERS = [
        FilterParameter(name="targets_json", label="Color Targets", param_type="json",
                        default="[]", description="JSON serialized color targets (internal use)"),
        FilterParameter(name="preview_mode", label="Preview Mode", param_type="choice",
                        default="result", choices=["result", "mask", "original"],
                        description="What to show in preview"),
        FilterParameter(name="invert_mask", label="Invert Mask", param_type="bool", default=False,
                        description="Invert the transparency mask (keep only selected colors)"),
        FilterParameter(name="contiguous", label="Contiguous", param_type="bool", default=False,
                        description="Only remove areas connected to the picked points "
                                    "(or touching the image border)"),
        FilterParameter(name="cut_edge", label="Cut Edge (px)", param_type="int", default=0,
                        min_value=-10, max_value=10,
                        description="Moves where the cut happens. Positive = cut deeper into the "
                                    "design, negative = keep more around it. The cut is always "
                                    "hard: pixels are either kept or fully transparent."),
        FilterParameter(name="defringe", label="Clean Edge Color", param_type="bool", default=True,
                        description="Removes the tint of the removed color from the outermost "
                                    "kept pixels (no white/colored halo). Opacity is not changed."),
    ]

    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        self._targets: List[ColorTarget] = []
        try:
            self._targets = [ColorTarget.from_dict(t)
                             for t in json.loads(self._params.get("targets_json", "[]"))]
        except Exception:
            self._targets = []

    # ---------------------------------------------------------------- targets
    def add_target(self, color: Tuple[float, float, float],
                   tolerance: float = 0.1, feather: float = 0.0,
                   seed: Optional[Tuple[float, float]] = None) -> None:
        """Add a new target color (seed = normalized (x, y) of where it was picked)."""
        seeds = [tuple(seed)] if seed is not None else []
        self._targets.append(ColorTarget(color=tuple(color), tolerance=tolerance,
                                         feather=feather, seeds=seeds))
        self._update_targets_json()

    def remove_target(self, index: int) -> bool:
        if 0 <= index < len(self._targets):
            self._targets.pop(index)
            self._update_targets_json()
            return True
        return False

    def update_target(self, index: int, **kwargs) -> bool:
        if 0 <= index < len(self._targets):
            target = self._targets[index]
            for key, value in kwargs.items():
                if hasattr(target, key):
                    setattr(target, key, value)
            self._update_targets_json()
            return True
        return False

    def get_targets(self) -> List[ColorTarget]:
        return list(self._targets)

    def clear_targets(self) -> None:
        self._targets.clear()
        self._update_targets_json()

    def _update_targets_json(self) -> None:
        self._params["targets_json"] = json.dumps([t.to_dict() for t in self._targets])

    # ---------------------------------------------------------------- processing
    def compute_mask(self, image: np.ndarray) -> Tuple[np.ndarray, np.ndarray]:
        """Return (mask 0/1 where 1 = remove, index of the closest target color per pixel)."""
        h, w = image.shape[:2]
        combined = np.zeros((h, w), dtype=np.float32)
        best = np.full((h, w), -1, dtype=np.int32)
        best_dist = np.full((h, w), np.inf, dtype=np.float32)
        active = [(i, t) for i, t in enumerate(self._targets) if t.enabled]
        if not active:
            return combined, best

        lab = rgb_to_lab(image[:, :, :3])
        contiguous = bool(self._params.get("contiguous", False))

        for i, t in active:
            target_lab = rgb_to_lab(np.array(t.color, dtype=np.float32))
            dist = np.sqrt(np.sum((lab - target_lab) ** 2, axis=2))
            tol = max(0.0, t.tolerance) * DELTA_E_SCALE
            m = (dist <= tol).astype(np.float32)  # hard cut: in or out, no gradient

            if contiguous:
                m = m * self._connected_region(m > 0, t.seeds, w, h)

            closer = dist < best_dist
            best[closer] = i
            best_dist[closer] = dist[closer]
            combined = np.maximum(combined, m)
        return combined.astype(np.float32), best

    @staticmethod
    def _connected_region(candidate: np.ndarray, seeds, w: int, h: int) -> np.ndarray:
        """Keep only the parts of `candidate` connected to the seeds (or the border)."""
        from scipy import ndimage
        labels, n = ndimage.label(candidate)
        if n == 0:
            return np.zeros_like(candidate, dtype=np.float32)
        keep = set()
        if seeds:
            for fx, fy in seeds:
                x = int(np.clip(round(fx * (w - 1)), 0, w - 1))
                y = int(np.clip(round(fy * (h - 1)), 0, h - 1))
                # snap to the nearest candidate pixel in a small window (seed may sit on an edge)
                r = 3
                win = labels[max(0, y - r):y + r + 1, max(0, x - r):x + r + 1]
                keep.update(int(v) for v in np.unique(win) if v)
        else:
            edge = np.concatenate([labels[0], labels[-1], labels[:, 0], labels[:, -1]])
            keep.update(int(v) for v in np.unique(edge) if v)
        if not keep:
            return np.zeros_like(candidate, dtype=np.float32)
        return np.isin(labels, list(keep)).astype(np.float32)

    def process(self, image: np.ndarray) -> np.ndarray:
        """Apply color transparency to image."""
        if not self.enabled or not self._targets:
            return image

        if image.shape[2] == 3:
            h, w = image.shape[:2]
            rgba = np.ones((h, w, 4), dtype=np.float32)
            rgba[:, :, :3] = image
            image = rgba

        result = image.astype(np.float32, copy=True)
        mask, best = self.compute_mask(image)
        removed = mask >= 0.5
        if self._params.get("invert_mask", False):
            removed = ~removed

        # Move the cut edge: positive grows the removed area into the design,
        # negative shrinks it (keeps more pixels around the design).
        cut = int(self._params.get("cut_edge", 0))
        if cut and removed.any():
            from scipy import ndimage
            disk = _disk(abs(cut))
            if cut > 0:
                removed = ndimage.binary_dilation(removed, structure=disk)
            else:
                removed = ndimage.binary_erosion(removed, structure=disk, border_value=1)

        # Clean edge color: the outermost kept pixels are usually a blend of the design
        # and the removed color (anti-aliasing). Un-mix the removed color from them so
        # no halo remains. Opacity stays as-is: the edge is a hard cut.
        if (self._params.get("defringe", True) and not self._params.get("invert_mask", False)
                and removed.any()):
            from scipy import ndimage
            band = ndimage.binary_dilation(removed, iterations=FRINGE_BAND_PX) & ~removed
            band &= best >= 0
            if band.any():
                colors = np.array([t.color for t in self._targets], dtype=np.float32)
                bg = colors[best[band]]
                c = result[band, :3]
                up = np.where(c > bg, (c - bg) / np.maximum(1.0 - bg, 1e-4), 0.0)
                down = np.where(c < bg, (bg - c) / np.maximum(bg, 1e-4), 0.0)
                a = np.clip(np.max(np.maximum(up, down), axis=1), 0.0, 1.0)
                fg = np.where(a[:, None] > 0.05, (c - bg) / np.maximum(a[:, None], 1e-4) + bg, c)
                result[band, :3] = np.clip(fg, 0.0, 1.0)

        alpha = np.where(removed, 0.0, result[:, :, 3]).astype(np.float32)
        result[:, :, 3] = alpha
        result[removed] = 0.0  # empty pixels carry no color or extra ink (W1/W2...)

        preview_mode = self._params.get("preview_mode", "result")
        if preview_mode == "mask":
            # White = kept, black = removed
            result[:, :, :3] = alpha[:, :, None]
            result[:, :, 3] = 1.0
        elif preview_mode == "original":
            return image
        return result

    # ---------------------------------------------------------------- serialization
    def serialize(self) -> dict:
        data = super().serialize()
        data["targets"] = [t.to_dict() for t in self._targets]
        return data

    @classmethod
    def deserialize(cls, data: dict) -> 'ColorTransparencyFilter':
        # Note: don't mutate `data` - undo history re-uses these dicts
        filter_obj = cls(**data.get("params", {}))
        filter_obj.enabled = data.get("enabled", True)
        if "targets" in data:
            filter_obj._targets = [ColorTarget.from_dict(t) for t in data["targets"]]
            filter_obj._update_targets_json()
        return filter_obj
