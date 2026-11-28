"""Image processing utilities."""

from __future__ import annotations
import base64
import io
from typing import Tuple, Optional, Union
import numpy as np
from PIL import Image


# Type aliases
ImageArray = np.ndarray  # (H, W, 4) RGBA, float32 0-1 or uint8 0-255


def load_image(path: str) -> ImageArray:
    """Load image from file path as RGBA float32 0-1."""
    img = Image.open(path).convert("RGBA")
    arr = np.array(img, dtype=np.float32) / 255.0
    return arr


def load_image_from_bytes(data: bytes) -> ImageArray:
    """Load image from bytes as RGBA float32 0-1."""
    img = Image.open(io.BytesIO(data)).convert("RGBA")
    arr = np.array(img, dtype=np.float32) / 255.0
    return arr


def save_image(image: ImageArray, path: str, dpi: Tuple[int, int] = (300, 300)) -> None:
    """Save image array to file."""
    img = array_to_pil(image)
    img.save(path, dpi=dpi)


def array_to_pil(image: ImageArray) -> Image.Image:
    """Convert numpy array to an RGBA PIL Image.

    Extra ink channels beyond RGBA (e.g. W1/W2 from the White Ink filter) can't be
    stored in a normal image, so only the first 4 channels are used.
    """
    image = ensure_rgba(image[:, :, :4] if image.ndim == 3 and image.shape[2] > 4 else image)
    if image.dtype != np.uint8:
        img_arr = np.clip(image * 255, 0, 255).round().astype(np.uint8)
    else:
        img_arr = image
    return Image.fromarray(np.ascontiguousarray(img_arr), mode="RGBA")


def pil_to_array(img: Image.Image) -> ImageArray:
    """Convert PIL Image to numpy array (float32 0-1)."""
    img = img.convert("RGBA")
    return np.array(img, dtype=np.float32) / 255.0


def image_to_base64(image: ImageArray, format: str = "PNG") -> str:
    """Convert image array to base64 encoded string."""
    img = array_to_pil(image)
    buffer = io.BytesIO()
    img.save(buffer, format=format)
    return base64.b64encode(buffer.getvalue()).decode("ascii")


def base64_to_image(data: str) -> ImageArray:
    """Convert base64 string to image array."""
    img_data = base64.b64decode(data)
    return load_image_from_bytes(img_data)


def resize_image(image: ImageArray, width: int, height: int, 
                 method: str = "lanczos") -> ImageArray:
    """Resize image to target dimensions.

    Works for any number of channels (RGBA plus extra ink channels such as W1/W2)
    and keeps float precision: each channel is resized as a 32-bit float image.
    """
    resample_method = getattr(Image.Resampling, method.upper(), Image.Resampling.LANCZOS)
    img = normalize_image(image)
    if img.ndim == 2:
        img = img[:, :, None]
    channels = [
        np.asarray(Image.fromarray(np.ascontiguousarray(img[:, :, c], dtype=np.float32))
                   .resize((width, height), resample=resample_method), dtype=np.float32)
        for c in range(img.shape[2])
    ]
    return np.clip(np.stack(channels, axis=2), 0.0, 1.0)


def downsample_for_preview(image: ImageArray, max_dim: int = 1024) -> ImageArray:
    """Downsample image for preview while maintaining aspect ratio."""
    h, w = image.shape[:2]
    if max(h, w) <= max_dim:
        return image
    scale = max_dim / max(h, w)
    new_w = int(w * scale)
    new_h = int(h * scale)
    return resize_image(image, new_w, new_h)


def normalize_image(image: ImageArray) -> ImageArray:
    """Ensure image is float32 in range 0-1."""
    if image.dtype == np.uint8:
        return image.astype(np.float32) / 255.0
    elif image.dtype == np.float32 or image.dtype == np.float64:
        return np.clip(image, 0.0, 1.0).astype(np.float32)
    else:
        return image.astype(np.float32) / 255.0


def ensure_rgba(image: ImageArray) -> ImageArray:
    """Ensure image has 4 channels (RGBA)."""
    if image.ndim == 2:
        # Grayscale
        h, w = image.shape
        rgba = np.zeros((h, w, 4), dtype=np.float32)
        rgba[:, :, 0] = rgba[:, :, 1] = rgba[:, :, 2] = image
        rgba[:, :, 3] = 1.0
        return rgba
    elif image.shape[2] == 3:
        # RGB
        h, w = image.shape[:2]
        rgba = np.zeros((h, w, 4), dtype=np.float32)
        rgba[:, :, :3] = image
        rgba[:, :, 3] = 1.0
        return rgba
    elif image.shape[2] == 4:
        return image
    else:
        raise ValueError(f"Unsupported channel count: {image.shape[2]}")


def blend_images(bottom: ImageArray, top: ImageArray, 
                 mode: str = "normal", opacity: float = 1.0) -> ImageArray:
    """Blend two images with specified blend mode."""
    # Ensure both are normalized
    bottom = normalize_image(bottom)
    top = normalize_image(top)
    
    if mode == "normal":
        # Standard alpha blending
        alpha = top[:, :, 3:4] * opacity
        return bottom * (1 - alpha) + top[:, :, :3] * alpha
    elif mode == "multiply":
        alpha = top[:, :, 3:4] * opacity
        return bottom * (1 - alpha) + (bottom * top[:, :, :3]) * alpha
    elif mode == "screen":
        alpha = top[:, :, 3:4] * opacity
        return bottom * (1 - alpha) + (1 - (1 - bottom) * (1 - top[:, :, :3])) * alpha
    elif mode == "overlay":
        alpha = top[:, :, 3:4] * opacity
        mask = bottom < 0.5
        result = np.where(mask, 2 * bottom * top[:, :, :3], 1 - 2 * (1 - bottom) * (1 - top[:, :, :3]))
        return bottom * (1 - alpha) + result * alpha
    else:
        return top * opacity + bottom * (1 - opacity)


def color_distance_rgb(c1: np.ndarray, c2: np.ndarray) -> np.ndarray:
    """Calculate Euclidean distance between colors in RGB space."""
    return np.sqrt(np.sum((c1 - c2) ** 2, axis=-1))


def color_distance_lab(c1: np.ndarray, c2: np.ndarray) -> np.ndarray:
    """Calculate Delta-E (CIE76) distance in Lab space."""
    # Simplified - assumes input is sRGB 0-1
    from skimage.color import rgb2lab
    lab1 = rgb2lab(c1.reshape(-1, 3)).reshape(c1.shape)
    lab2 = rgb2lab(c2.reshape(-1, 3)).reshape(c2.shape)
    return np.sqrt(np.sum((lab1 - lab2) ** 2, axis=-1))


def create_checkerboard(width: int, height: int, 
                        square_size: int = 16,
                        color1: Tuple[float, float, float, float] = (0.8, 0.8, 0.8, 1.0),
                        color2: Tuple[float, float, float, float] = (0.5, 0.5, 0.5, 1.0)) -> ImageArray:
    """Create a checkerboard pattern for transparency visualization."""
    board = np.zeros((height, width, 4), dtype=np.float32)
    y_indices = (np.arange(height) // square_size) % 2
    x_indices = (np.arange(width) // square_size) % 2
    pattern = (y_indices[:, None] + x_indices[None, :]) % 2
    board[pattern == 0] = color1
    board[pattern == 1] = color2
    return board


def apply_gamma(image: ImageArray, gamma: float = 2.2) -> ImageArray:
    """Apply gamma correction."""
    return np.power(np.clip(image, 0, 1), 1.0 / gamma)


def remove_gamma(image: ImageArray, gamma: float = 2.2) -> ImageArray:
    """Remove gamma correction (linearize)."""
    return np.power(np.clip(image, 0, 1), gamma)


def get_image_info(image: ImageArray) -> dict:
    """Get basic info about image."""
    return {
        "width": image.shape[1],
        "height": image.shape[0],
        "channels": image.shape[2] if image.ndim == 3 else 1,
        "dtype": str(image.dtype),
        "min": float(image.min()),
        "max": float(image.max()),
        "mean": float(image.mean()),
    }