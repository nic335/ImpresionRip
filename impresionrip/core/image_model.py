"""Image data model with filter chain and preview management."""

from __future__ import annotations
import numpy as np
from dataclasses import dataclass, field
from typing import Optional, Dict, Any, Callable, List
import weakref

from .filters.base import FilterChain, Filter
from .output import OutputSettings
from impresionrip.utils.image_utils import ImageArray, normalize_image, downsample_for_preview, get_image_info


@dataclass
class ImageMetadata:
    """Metadata associated with an image."""
    filename: str = ""
    width: int = 0
    height: int = 0
    dpi: tuple = (300, 300)
    color_space: str = "sRGB"
    icc_profile: Optional[bytes] = None
    extra: Dict[str, Any] = field(default_factory=dict)


class ImageModel:
    """
    Central image model managing original, processed, and preview images.
    Handles filter chain, dirty tracking, and callbacks.
    """

    def __init__(self):
        self._original: Optional[ImageArray] = None
        self._processed: Optional[ImageArray] = None
        self._preview_original: Optional[ImageArray] = None
        self._preview_processed: Optional[ImageArray] = None
        self._metadata = ImageMetadata()
        self._filter_chain = FilterChain()
        self._dirty: bool = True
        self._preview_dirty: bool = True
        self._preview_max_dim: int = 1024
        self._callbacks: List[Callable[[str], None]] = []
        self._processing: bool = False
        # Final stage: no partial transparency in the output (see core/output.py)
        self.output: OutputSettings = OutputSettings()

    @property
    def original(self) -> Optional[ImageArray]:
        return self._original

    @property
    def processed(self) -> Optional[ImageArray]:
        if self._dirty and not self._processing:
            self._reprocess()
        return self._processed

    @property
    def preview_original(self) -> Optional[ImageArray]:
        if self._preview_dirty:
            self._update_previews()
        return self._preview_original

    @property
    def preview_processed(self) -> Optional[ImageArray]:
        if self._preview_dirty:
            self._update_previews()
        return self._preview_processed

    @property
    def metadata(self) -> ImageMetadata:
        return self._metadata

    @property
    def filter_chain(self) -> FilterChain:
        return self._filter_chain

    @property
    def has_image(self) -> bool:
        return self._original is not None

    @property
    def is_dirty(self) -> bool:
        return self._dirty

    @property
    def is_processing(self) -> bool:
        return self._processing

    def set_original(self, image: ImageArray, metadata: Optional[ImageMetadata] = None) -> None:
        """Set the original image and reset processing."""
        self._original = normalize_image(image)
        if metadata:
            self._metadata = metadata
        else:
            self._metadata = ImageMetadata(
                width=image.shape[1],
                height=image.shape[0],
            )
        self._processed = None
        self._preview_original = None
        self._preview_processed = None
        self._dirty = True
        self._preview_dirty = True
        self._notify("image_changed")

    def load_from_file(self, path: str) -> bool:
        """Load image from file."""
        try:
            from ..utils.image_utils import load_image
            image = load_image(path)
            metadata = ImageMetadata(filename=path)
            self.set_original(image, metadata)
            return True
        except Exception as e:
            print(f"Error loading image: {e}")
            return False

    def load_from_base64(self, data: str, filename: str = "") -> bool:
        """Load image from base64 string."""
        try:
            from ..utils.image_utils import base64_to_image
            image = base64_to_image(data)
            metadata = ImageMetadata(filename=filename)
            self.set_original(image, metadata)
            return True
        except Exception as e:
            print(f"Error loading image from base64: {e}")
            return False

    def add_filter(self, filter_obj: Filter) -> None:
        """Add a filter to the chain."""
        self._filter_chain.add_filter(filter_obj)
        self._dirty = True
        self._preview_dirty = True
        self._notify("filter_added")

    def remove_filter(self, index: int) -> bool:
        """Remove filter at index."""
        removed = self._filter_chain.remove_filter(index)
        if removed:
            self._dirty = True
            self._preview_dirty = True
            self._notify("filter_removed")
            return True
        return False

    def move_filter(self, from_index: int, to_index: int) -> None:
        """Move filter in chain."""
        self._filter_chain.move_filter(from_index, to_index)
        self._dirty = True
        self._preview_dirty = True
        self._notify("filter_moved")

    def set_filter_enabled(self, index: int, enabled: bool) -> None:
        """Enable/disable a filter."""
        filter_obj = self._filter_chain.get_filter(index)
        if filter_obj:
            filter_obj.enabled = enabled
            self._dirty = True
            self._preview_dirty = True
            self._notify("filter_changed")

    def update_filter_param(self, index: int, param_name: str, value: Any) -> None:
        """Update a filter parameter."""
        filter_obj = self._filter_chain.get_filter(index)
        if filter_obj:
            filter_obj.set_param(param_name, value)
            self._dirty = True
            self._preview_dirty = True
            self._notify("filter_param_changed")

    def _reprocess(self) -> None:
        """Reprocess the image through the filter chain."""
        if self._original is None or self._processing:
            return
        
        self._processing = True
        try:
            processed = self._filter_chain.process(self._original.copy())
            self._processed = self.output.apply(processed)
            self._dirty = False
            self._notify("processed_changed")
        finally:
            self._processing = False

    def _update_previews(self) -> None:
        """Update preview images (downsampled for UI)."""
        if self._original is not None:
            self._preview_original = downsample_for_preview(self._original, self._preview_max_dim)
        if self._processed is not None:
            self._preview_processed = downsample_for_preview(self._processed, self._preview_max_dim)
        elif self._original is not None:
            # Show original with filters preview if not fully processed
            self._preview_processed = downsample_for_preview(self._original, self._preview_max_dim)
        self._preview_dirty = False
        self._notify("preview_changed")

    def force_reprocess(self) -> None:
        """Force full reprocess and preview update."""
        self._dirty = True
        self._preview_dirty = True
        self._reprocess()
        self._update_previews()

    def set_preview_max_dim(self, dim: int) -> None:
        """Set maximum dimension for preview images."""
        self._preview_max_dim = dim
        self._preview_dirty = True

    def get_original_for_export(self) -> Optional[ImageArray]:
        """Get original image at full resolution for export."""
        return self._original

    def get_processed_for_export(self) -> Optional[ImageArray]:
        """Get processed image at full resolution for export."""
        if self._dirty:
            self._reprocess()
        return self._processed

    def register_callback(self, callback: Callable[[str], None]) -> None:
        """Register a callback for model changes."""
        self._callbacks.append(callback)

    def unregister_callback(self, callback: Callable[[str], None]) -> None:
        """Unregister a callback."""
        if callback in self._callbacks:
            self._callbacks.remove(callback)

    def _notify(self, event: str) -> None:
        """Notify all callbacks of an event."""
        for callback in self._callbacks:
            try:
                callback(event)
            except Exception as e:
                print(f"Callback error: {e}")

    def get_info(self) -> Dict[str, Any]:
        """Get information about current image state."""
        info = {
            "has_image": self.has_image,
            "dirty": self._dirty,
            "processing": self._processing,
            "filter_count": len(self._filter_chain.get_all_filters()),
        }
        if self._original is not None:
            info["original"] = get_image_info(self._original)
        if self._processed is not None:
            info["processed"] = get_image_info(self._processed)
        return info

    def clear(self) -> None:
        """Clear all image data."""
        self._original = None
        self._processed = None
        self._preview_original = None
        self._preview_processed = None
        self._filter_chain = FilterChain()
        self._dirty = True
        self._preview_dirty = True
        self._metadata = ImageMetadata()
        self._notify("cleared")