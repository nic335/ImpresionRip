"""Base filter classes and filter pipeline infrastructure."""

from __future__ import annotations
from abc import ABC, abstractmethod
from dataclasses import dataclass, field, asdict
from typing import Any, Dict, List, Optional, Type
import numpy as np
import copy


@dataclass
class FilterParameter:
    """Describes a single filter parameter for UI generation."""
    name: str
    label: str
    param_type: str  # 'float', 'int', 'bool', 'color', 'choice', 'curve'
    default: Any
    min_value: Optional[float] = None
    max_value: Optional[float] = None
    step: Optional[float] = None
    choices: Optional[List[str]] = None
    description: str = ""


class Filter(ABC):
    """Abstract base class for all image filters."""

    # Class-level metadata
    FILTER_TYPE: str = "base"
    DISPLAY_NAME: str = "Base Filter"
    DESCRIPTION: str = ""
    PARAMETERS: List[FilterParameter] = []

    def __init__(self, **kwargs):
        self.enabled: bool = True
        self._params: Dict[str, Any] = {}
        # Initialize with defaults
        for param in self.PARAMETERS:
            self._params[param.name] = kwargs.get(param.name, param.default)
        # Allow override of any provided kwargs
        for key, value in kwargs.items():
            if key in self._params:
                self._params[key] = value

    @property
    def params(self) -> Dict[str, Any]:
        """Get a copy of current parameters."""
        return copy.deepcopy(self._params)

    def set_param(self, name: str, value: Any) -> None:
        """Set a parameter value with validation."""
        if name in self._params:
            # Find parameter definition for validation
            param_def = next((p for p in self.PARAMETERS if p.name == name), None)
            if param_def:
                if param_def.param_type in ('int', 'float') and param_def.min_value is not None:
                    value = max(param_def.min_value, min(param_def.max_value, value))
            self._params[name] = value

    def get_param(self, name: str, default: Any = None) -> Any:
        """Get a parameter value."""
        return self._params.get(name, default)

    @abstractmethod
    def process(self, image: np.ndarray) -> np.ndarray:
        """
        Process the image.
        
        Args:
            image: Input image as numpy array (H, W, 4) RGBA, float32 0-1 or uint8 0-255
            
        Returns:
            Processed image as numpy array (H, W, 4) RGBA
        """
        pass

    def serialize(self) -> Dict[str, Any]:
        """Serialize filter to dictionary for project saving."""
        return {
            "type": self.FILTER_TYPE,
            "enabled": self.enabled,
            "params": self.params
        }

    @classmethod
    def deserialize(cls: Type['Filter'], data: Dict[str, Any]) -> 'Filter':
        """Create filter instance from serialized data."""
        filter_instance = cls(**data.get("params", {}))
        filter_instance.enabled = data.get("enabled", True)
        return filter_instance

    def reset_to_defaults(self) -> None:
        """Reset all parameters to defaults."""
        for param in self.PARAMETERS:
            self._params[param.name] = param.default


class FilterChain:
    """Manages a chain of filters with undo/redo support."""

    def __init__(self):
        self._filters: List[Filter] = []
        self._history: List[List[Filter]] = []
        self._history_index: int = -1
        self._max_history: int = 50
        # Save initial empty state
        self._save_state()

    def add_filter(self, filter_instance: Filter) -> None:
        """Add a filter to the end of the chain."""
        self._filters.append(filter_instance)
        self._save_state()

    def insert_filter(self, index: int, filter_instance: Filter) -> None:
        """Insert a filter at a specific position."""
        self._filters.insert(index, filter_instance)
        self._save_state()

    def remove_filter(self, index: int) -> Optional[Filter]:
        """Remove and return a filter at index."""
        if 0 <= index < len(self._filters):
            removed = self._filters.pop(index)
            self._save_state()
            return removed
        return None

    def move_filter(self, from_index: int, to_index: int) -> None:
        """Move a filter to a new position."""
        if 0 <= from_index < len(self._filters) and 0 <= to_index < len(self._filters):
            filter_obj = self._filters.pop(from_index)
            self._filters.insert(to_index, filter_obj)
            self._save_state()

    def get_filter(self, index: int) -> Optional[Filter]:
        """Get filter at index."""
        if 0 <= index < len(self._filters):
            return self._filters[index]
        return None

    def get_all_filters(self) -> List[Filter]:
        """Get all filters in order."""
        return list(self._filters)

    def set_filters(self, filters: List[Filter]) -> None:
        """Replace entire filter chain."""
        self._filters = list(filters)
        self._save_state()

    def process(self, image: np.ndarray) -> np.ndarray:
        """Process image through all enabled filters in order."""
        result = image
        for filter_obj in self._filters:
            if filter_obj.enabled:
                result = filter_obj.process(result)
        return result

    def _save_state(self) -> None:
        """Save current state to history for undo/redo."""
        # Deep copy filters for history
        state = [self._serialize_filter(f) for f in self._filters]
        # Truncate future history
        self._history = self._history[:self._history_index + 1]
        self._history.append(state)
        if len(self._history) > self._max_history:
            self._history.pop(0)
        else:
            self._history_index += 1

    def _serialize_filter(self, filter_obj: Filter) -> Dict[str, Any]:
        """Serialize a filter for history."""
        return filter_obj.serialize()

    def _deserialize_filter(self, data: Dict[str, Any]) -> Filter:
        """Deserialize a filter from history data."""
        # Import here to avoid circular imports
        from . import FILTER_REGISTRY
        filter_type = data.get("type", "base")
        filter_class = FILTER_REGISTRY.get(filter_type, Filter)
        return filter_class.deserialize(data)

    def undo(self) -> bool:
        """Undo last change."""
        if self._history_index > 0:
            self._history_index -= 1
            self._filters = [self._deserialize_filter(d) for d in self._history[self._history_index]]
            return True
        return False

    def redo(self) -> bool:
        """Redo last undone change."""
        if self._history_index < len(self._history) - 1:
            self._history_index += 1
            self._filters = [self._deserialize_filter(d) for d in self._history[self._history_index]]
            return True
        return False

    def can_undo(self) -> bool:
        return self._history_index > 0

    def can_redo(self) -> bool:
        return self._history_index < len(self._history) - 1

    def serialize(self) -> List[Dict[str, Any]]:
        """Serialize entire filter chain."""
        return [f.serialize() for f in self._filters]

    @classmethod
    def deserialize(cls, data: List[Dict[str, Any]]) -> 'FilterChain':
        """Create filter chain from serialized data."""
        chain = cls()
        from . import FILTER_REGISTRY
        for filter_data in data:
            filter_type = filter_data.get("type", "base")
            filter_class = FILTER_REGISTRY.get(filter_type, Filter)
            chain.add_filter(filter_class.deserialize(filter_data))
        return chain


# Filter registry for deserialization
FILTER_REGISTRY: Dict[str, Type[Filter]] = {}


def register_filter(filter_class: Type[Filter]) -> Type[Filter]:
    """Decorator to register a filter class for deserialization."""
    FILTER_REGISTRY[filter_class.FILTER_TYPE] = filter_class
    return filter_class