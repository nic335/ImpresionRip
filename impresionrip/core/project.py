"""Project file I/O - JSON with base64 embedded image."""

from __future__ import annotations
import json
import base64
from dataclasses import dataclass, asdict, field
from datetime import datetime
from typing import Dict, Any, Optional, List
from pathlib import Path

from .output import OutputSettings
from .image_model import ImageModel, ImageMetadata
from .filters.base import FilterChain, FILTER_REGISTRY, Filter


PROJECT_VERSION = 2
PROJECT_EXTENSION = ".irip"


@dataclass
class ProjectMetadata:
    """Project metadata."""
    created: str = field(default_factory=lambda: datetime.now().isoformat())
    modified: str = field(default_factory=lambda: datetime.now().isoformat())
    author: str = ""
    notes: str = ""
    version: int = PROJECT_VERSION
    app_version: str = "0.1.0"


@dataclass
class ColorManagementSettings:
    """Color management settings."""
    input_profile: str = "sRGB"
    monitor_profile: str = ""
    output_profile: str = ""
    rendering_intent: str = "perceptual"  # perceptual, relative_colorimetric, absolute_colorimetric, saturation
    soft_proof: bool = False
    gamut_warning: bool = False


@dataclass
class WhiteInkSettings:
    """White ink/underbase settings."""
    enabled: bool = True
    mode: str = "variable"  # solid, choke, spread, variable
    w1_mode: str = "invaginate"  # invaginate, extend, normal
    w1_choke_mm: float = 0.20
    w1_choke_px: int = 2
    w2_mode: str = "extend"  # invaginate, extend, normal
    w2_spread_mm: float = 0.20
    w2_spread_px: int = 2
    density_curve: List[List[float]] = field(default_factory=lambda: [[0, 0], [1, 1]])
    min_threshold: float = 0.05
    preview_fabric_color: List[float] = field(default_factory=lambda: [0.1, 0.1, 0.1, 1.0])


@dataclass
class InkLimitsSettings:
    """Ink limiting settings."""
    per_channel: Dict[str, float] = field(default_factory=lambda: {
        "C": 100, "M": 100, "Y": 90, "K": 100, "W1": 80, "W2": 80, "V": 50
    })
    total_limit: float = 300
    black_generation: str = "gcr"  # ucr, gcr
    black_start: float = 0.4
    black_width: float = 0.6


@dataclass
class LinearizationSettings:
    """Linearization/calibration curves."""
    curves: Dict[str, List[List[float]]] = field(default_factory=dict)  # channel -> [[in, out], ...]
    enabled: bool = False


@dataclass
class LayoutSettings:
    """Layout/nesting settings."""
    enabled: bool = False
    sheet_width_mm: float = 300
    sheet_height_mm: float = 0  # 0 = roll
    margin_mm: float = 5
    gutter_mm: float = 3
    bleed_mm: float = 3
    rotation_allowed: bool = True
    mirror_x: bool = False
    mirror_y: bool = False
    step_repeat: bool = False
    step_x_mm: float = 0
    step_y_mm: float = 0
    pattern: str = "grid"  # grid, brick, hex
    registration_marks: bool = True
    color_bars: bool = True


class Project:
    """Project container with image, filters, and all settings."""

    def __init__(self):
        self.metadata = ProjectMetadata()
        self.image_data: str = ""  # base64 encoded PNG
        self.image_name: str = ""
        self.image_metadata: ImageMetadata = ImageMetadata()
        self.color_management = ColorManagementSettings()
        self.white_ink = WhiteInkSettings()
        self.ink_limits = InkLimitsSettings()
        self.linearization = LinearizationSettings()
        self.layout = LayoutSettings()
        self.filters: List[Dict[str, Any]] = []
        self.custom_data: Dict[str, Any] = {}
        self.output = OutputSettings()

    def to_dict(self) -> Dict[str, Any]:
        """Convert project to dictionary for JSON serialization."""
        return {
            "version": PROJECT_VERSION,
            "metadata": asdict(self.metadata),
            "image_data": self.image_data,
            "image_name": self.image_name,
            "image_metadata": {
                "filename": self.image_metadata.filename,
                "width": self.image_metadata.width,
                "height": self.image_metadata.height,
                "dpi": self.image_metadata.dpi,
                "color_space": self.image_metadata.color_space,
                "extra": self.image_metadata.extra,
            },
            "color_management": asdict(self.color_management),
            "white_ink": asdict(self.white_ink),
            "ink_limits": asdict(self.ink_limits),
            "linearization": asdict(self.linearization),
            "layout": asdict(self.layout),
            "filters": self.filters,
            "output": self.output.to_dict(),
            "custom_data": self.custom_data,
        }

    def to_json(self, indent: int = 2) -> str:
        """Serialize project to JSON string."""
        return json.dumps(self.to_dict(), indent=indent)

    def save(self, path: str) -> bool:
        """Save project to file."""
        try:
            self.metadata.modified = datetime.now().isoformat()
            with open(path, 'w', encoding='utf-8') as f:
                f.write(self.to_json())
            return True
        except Exception as e:
            print(f"Error saving project: {e}")
            return False

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> 'Project':
        """Create project from dictionary."""
        project = cls()
        project.metadata = ProjectMetadata(**data.get("metadata", {}))
        project.image_data = data.get("image_data", "")
        project.image_name = data.get("image_name", "")
        
        img_meta = data.get("image_metadata", {})
        project.image_metadata = ImageMetadata(
            filename=img_meta.get("filename", ""),
            width=img_meta.get("width", 0),
            height=img_meta.get("height", 0),
            dpi=tuple(img_meta.get("dpi", (300, 300))),
            color_space=img_meta.get("color_space", "sRGB"),
            extra=img_meta.get("extra", {}),
        )
        
        project.color_management = ColorManagementSettings(**data.get("color_management", {}))
        project.white_ink = WhiteInkSettings(**data.get("white_ink", {}))
        project.ink_limits = InkLimitsSettings(**data.get("ink_limits", {}))
        project.linearization = LinearizationSettings(**data.get("linearization", {}))
        project.layout = LayoutSettings(**data.get("layout", {}))
        project.filters = data.get("filters", [])
        project.custom_data = data.get("custom_data", {})
        project.output = OutputSettings.from_dict(data.get("output", {}))
        
        return project

    @classmethod
    def from_json(cls, json_str: str) -> 'Project':
        """Create project from JSON string."""
        return cls.from_dict(json.loads(json_str))

    @classmethod
    def load(cls, path: str) -> Optional['Project']:
        """Load project from file."""
        try:
            with open(path, 'r', encoding='utf-8') as f:
                data = json.load(f)
            return cls.from_dict(data)
        except Exception as e:
            print(f"Error loading project: {e}")
            return None

    def apply_to_model(self, model: ImageModel) -> bool:
        """Apply project settings to an ImageModel."""
        try:
            # Load image
            if self.image_data:
                model.load_from_base64(self.image_data, self.image_name)
            else:
                return False
            
            # Apply filter chain
            from .filters.base import FILTER_REGISTRY
            model.filter_chain.set_filters([])
            for filter_data in self.filters:
                filter_type = filter_data.get("type", "base")
                filter_class = FILTER_REGISTRY.get(filter_type, Filter)
                model.filter_chain.add_filter(filter_class.deserialize(filter_data))
            
            model.output = OutputSettings.from_dict(self.output.to_dict())

            # Force reprocess
            model.force_reprocess()
            return True
        except Exception as e:
            print(f"Error applying project to model: {e}")
            return False

    @classmethod
    def from_model(cls, model: ImageModel, image_name: str = "") -> 'Project':
        """Create project from ImageModel."""
        project = cls()
        project.image_name = image_name or model.metadata.filename
        
        # Embed image as base64
        if model.original is not None:
            from impresionrip.utils.image_utils import image_to_base64
            project.image_data = image_to_base64(model.original)
            project.image_metadata = model.metadata
        
        # Save filter chain
        project.filters = model.filter_chain.serialize()
        project.output = OutputSettings.from_dict(model.output.to_dict())
        
        return project


def create_project_from_image(image_path: str, image_array: Optional[Any] = None) -> Project:
    """Create a new project from an image file."""
    from impresionrip.utils.image_utils import load_image, image_to_base64
    
    project = Project()
    project.image_name = Path(image_path).name
    
    if image_array is not None:
        project.image_data = image_to_base64(image_array)
        project.image_metadata = ImageMetadata(
            filename=image_path,
            width=image_array.shape[1],
            height=image_array.shape[0],
        )
    else:
        img = load_image(image_path)
        project.image_data = image_to_base64(img)
        project.image_metadata = ImageMetadata(
            filename=image_path,
            width=img.shape[1],
            height=img.shape[0],
        )
    
    return project