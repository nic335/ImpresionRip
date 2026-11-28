"""numpy <-> Qt image conversion."""

from __future__ import annotations
import numpy as np
from PySide6.QtGui import QImage, QPixmap


def to_rgba8(image: np.ndarray) -> np.ndarray:
    """Float/uint8 image with 1-6 channels -> contiguous uint8 RGBA (H, W, 4)."""
    if image.ndim == 2:
        image = np.repeat(image[:, :, None], 3, axis=2)
    if image.shape[2] > 4:
        image = image[:, :, :4]  # extra ink channels (W1/W2) aren't displayable
    if image.dtype != np.uint8:
        image = np.clip(image * 255.0 + 0.5, 0, 255).astype(np.uint8)
    if image.shape[2] == 3:
        alpha = np.full(image.shape[:2] + (1,), 255, np.uint8)
        image = np.concatenate([image, alpha], axis=2)
    return np.ascontiguousarray(image)


def to_qimage(image: np.ndarray) -> QImage:
    rgba = to_rgba8(image)
    h, w = rgba.shape[:2]
    return QImage(rgba.data, w, h, 4 * w, QImage.Format.Format_RGBA8888).copy()


def to_qpixmap(image: np.ndarray) -> QPixmap:
    return QPixmap.fromImage(to_qimage(image))


def mask_to_qimage(mask: np.ndarray, on=(17, 17, 17), off=(255, 255, 255)) -> QImage:
    """Boolean mask -> RGB image (used for the halftone ramp preview)."""
    h, w = mask.shape
    rgb = np.empty((h, w, 3), np.uint8)
    rgb[mask] = on
    rgb[~mask] = off
    rgb = np.ascontiguousarray(rgb)
    return QImage(rgb.data, w, h, 3 * w, QImage.Format.Format_RGB888).copy()
