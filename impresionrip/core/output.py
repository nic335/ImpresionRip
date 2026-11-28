"""Final output stage: every pixel is either fully transparent or fully opaque.

DTF/UV-DTF printing can't print "half a pixel": white underbase and color are laid
down or not. So after all filters run, partial transparency is removed:

  * mode "shade" (default): a semi-transparent pixel becomes opaque, and its color is
    blended with the garment color by its opacity - a 40% black shadow on a black
    shirt becomes an opaque dark pixel that *looks* like the shade. Pixels below the
    minimum opacity become fully transparent.
  * mode "threshold": pixels at or above the minimum opacity keep their color and
    become opaque; the rest become fully transparent.

Fully transparent pixels carry no color and no extra ink (W1/W2...).
"""

from __future__ import annotations
from dataclasses import dataclass, asdict, field
from typing import Tuple, Dict, Any
import numpy as np

OUTPUT_MODES = ("shade", "threshold")


@dataclass
class OutputSettings:
    mode: str = "shade"
    min_opacity: float = 0.10  # 0-1: pixels below this become fully transparent
    garment_color: Tuple[float, float, float] = (0.0, 0.0, 0.0)  # RGB 0-1, used by "shade"

    def to_dict(self) -> Dict[str, Any]:
        d = asdict(self)
        d["garment_color"] = [float(c) for c in self.garment_color]
        return d

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "OutputSettings":
        mode = d.get("mode", "shade")
        return cls(mode=mode if mode in OUTPUT_MODES else "shade",
                   min_opacity=float(d.get("min_opacity", 0.10)),
                   garment_color=tuple(float(c) for c in d.get("garment_color", (0.0, 0.0, 0.0)))[:3])

    def apply(self, image: np.ndarray) -> np.ndarray:
        """Return a copy of `image` whose alpha is only 0 or 1."""
        return make_alpha_binary(image, self.mode, self.min_opacity, self.garment_color)


def make_alpha_binary(image: np.ndarray, mode: str = "shade", min_opacity: float = 0.10,
                      garment_color=(0.0, 0.0, 0.0)) -> np.ndarray:
    """Remove partial transparency (see module docstring). Works with extra ink channels."""
    if image is None or image.ndim != 3:
        return image
    if image.shape[2] < 4:
        return image  # no alpha channel: already fully opaque
    result = image.astype(np.float32, copy=True)
    alpha = np.clip(result[:, :, 3], 0.0, 1.0)
    # Pixels with exactly 0 opacity are never kept, whatever the minimum
    keep = (alpha >= max(min_opacity, 1e-6))

    if mode == "shade":
        partial = keep & (alpha < 1.0)
        if partial.any():
            a = alpha[partial][:, None]
            bg = np.asarray(garment_color, dtype=np.float32)[None, :3]
            result[partial, :3] = result[partial, :3] * a + bg * (1.0 - a)

    result[:, :, 3] = keep.astype(np.float32)
    result[~keep] = 0.0  # empty pixels: no color, no extra ink
    return result


def enforce_binary_alpha(image: np.ndarray) -> np.ndarray:
    """Safety net for exports: snap any leftover partial alpha at 50%."""
    if image is None or image.ndim != 3 or image.shape[2] < 4:
        return image
    a = image[:, :, 3]
    if np.all((a == 0.0) | (a == 1.0)):
        return image
    return make_alpha_binary(image, mode="threshold", min_opacity=0.5)
