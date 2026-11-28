"""Printer-specific profiles and presets."""

from __future__ import annotations
from dataclasses import dataclass, field, asdict
from typing import Dict, List, Any, Optional
import json
from pathlib import Path


@dataclass
class PrinterProfile:
    """Complete printer profile with all default settings."""
    name: str
    manufacturer: str
    model: str
    print_width_mm: float
    print_height_mm: float  # 0 = roll-fed
    resolutions: List[Dict[str, Any]] = field(default_factory=list)
    ink_channels: List[str] = field(default_factory=list)
    print_sequence: List[str] = field(default_factory=list)
    white_ink_defaults: Dict[str, Any] = field(default_factory=dict)
    screening_defaults: Dict[str, Any] = field(default_factory=dict)
    ink_limits_default: Dict[str, float] = field(default_factory=dict)
    linearization_default: Dict[str, Any] = field(default_factory=dict)
    maintenance_reminders: List[str] = field(default_factory=list)
    supported_software: List[str] = field(default_factory=list)
    dongle_required: bool = False
    notes: str = ""

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)
    
    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> 'PrinterProfile':
        return cls(**data)
    
    def to_json(self) -> str:
        return json.dumps(self.to_dict(), indent=2)
    
    @classmethod
    def from_json(cls, json_str: str) -> 'PrinterProfile':
        return cls.from_dict(json.loads(json_str))
    
    def save(self, path: str) -> bool:
        try:
            with open(path, 'w', encoding='utf-8') as f:
                f.write(self.to_json())
            return True
        except Exception as e:
            print(f"Error saving printer profile: {e}")
            return False
    
    @classmethod
    def load(cls, path: str) -> Optional['PrinterProfile']:
        try:
            with open(path, 'r', encoding='utf-8') as f:
                return cls.from_json(f.read())
        except Exception as e:
            print(f"Error loading printer profile: {e}")
            return None


# VF13 Pro Panda Profile
VF13_PRO_PANDA = PrinterProfile(
    name="Procolored VF13 Pro Panda",
    manufacturer="Procolored",
    model="VF13 Pro Panda",
    print_width_mm=300,
    print_height_mm=0,  # Roll-fed
    resolutions=[
        {"dpi_x": 720, "dpi_y": 1440, "passes": 16, "name": "Quality (16-pass)"},
        {"dpi_x": 1440, "dpi_y": 1440, "passes": 8, "name": "Speed (8-pass)"},
    ],
    ink_channels=["C", "M", "Y", "K", "W1", "W2", "V1", "V2", "V3", "V4", "V5", "V6"],
    print_sequence=["W1", "W2", "C", "M", "Y", "K", "V1", "V2", "V3", "V4", "V5", "V6"],
    white_ink_defaults={
        "w1_enabled": True,
        "w1_mode": "invaginate",
        "w1_choke_mm": 0.20,
        "w2_enabled": True,
        "w2_mode": "extend",
        "w2_spread_mm": 0.20,
        "density_curve": [[0, 0], [0.25, 0.5], [0.5, 0.8], [0.75, 0.95], [1, 1]],
        "min_threshold": 0.05,
    },
    screening_defaults={
        "algorithm": "hybrid",
        "lpi": 85,
        "angles": {"C": 15, "M": 75, "Y": 0, "K": 45, "W1": 45, "W2": 45, "V": 45},
        "layers": [
            {"pattern": "round_dots", "algorithm": "am", "angle": 45, "size": 4, "frequency": 85, "channel": "K"},
            {"pattern": "round_dots", "algorithm": "am", "angle": 15, "size": 4, "frequency": 85, "channel": "C"},
            {"pattern": "round_dots", "algorithm": "am", "angle": 75, "size": 4, "frequency": 85, "channel": "M"},
            {"pattern": "round_dots", "algorithm": "am", "angle": 0, "size": 4, "frequency": 85, "channel": "Y"},
        ],
    },
    ink_limits_default={
        "C": 100, "M": 100, "Y": 90, "K": 100, 
        "W1": 80, "W2": 80, "V": 50,
        "total": 300
    },
    linearization_default={
        "enabled": False,
        "curves": {}
    },
    maintenance_reminders=[
        "shake_white",
        "nozzle_check",
        "head_clean",
        "clean_wiper",
        "clean_capping",
        "empty_waste",
        "clean_encoder",
        "grease_rail",
    ],
    supported_software=["Pro RIP", "PrintExp"],
    dongle_required=True,
    notes="UV DTF printer with dual XP600 heads. Requires blue USB dongle for Pro RIP. "
          "White choke: W1=invaginate 0.20mm, W2=extend 0.20mm. "
          "Print sequence: White -> Color -> Varnish."
)

# F13 Pro Profile
F13_PRO = PrinterProfile(
    name="Procolored F13 Pro",
    manufacturer="Procolored",
    model="F13 Pro",
    print_width_mm=330,
    print_height_mm=0,
    resolutions=[
        {"dpi_x": 720, "dpi_y": 1440, "passes": 16, "name": "Quality"},
        {"dpi_x": 1440, "dpi_y": 1440, "passes": 8, "name": "Speed"},
    ],
    ink_channels=["C", "M", "Y", "K", "W1", "W2", "W3", "W4", "W5", "W6"],
    print_sequence=["W1", "W2", "W3", "W4", "W5", "W6", "C", "M", "Y", "K"],
    white_ink_defaults={
        "w1_enabled": True,
        "w1_mode": "invaginate",
        "w1_choke_mm": 0.20,
        "w2_enabled": True,
        "w2_mode": "extend",
        "w2_spread_mm": 0.20,
    },
    screening_defaults={
        "algorithm": "hybrid",
        "lpi": 85,
        "angles": {"C": 15, "M": 75, "Y": 0, "K": 45, "W": 45},
    },
    ink_limits_default={
        "C": 100, "M": 100, "Y": 90, "K": 100, "W": 80, "total": 300
    },
    maintenance_reminders=[
        "shake_white", "nozzle_check", "head_clean", "clean_wiper", "empty_waste"
    ],
    supported_software=["Pro RIP", "PrintExp"],
    dongle_required=True,
    notes="DTF printer with 6 white channels. White underbase critical for dark fabrics."
)

# Built-in profiles registry
BUILTIN_PROFILES: Dict[str, PrinterProfile] = {
    "vf13_pro_panda": VF13_PRO_PANDA,
    "f13_pro": F13_PRO,
}


def get_builtin_profiles() -> Dict[str, PrinterProfile]:
    """Get all built-in printer profiles."""
    return dict(BUILTIN_PROFILES)


def get_profile(profile_id: str) -> Optional[PrinterProfile]:
    """Get a built-in profile by ID."""
    return BUILTIN_PROFILES.get(profile_id)


def load_custom_profiles(directory: str) -> Dict[str, PrinterProfile]:
    """Load custom printer profiles from directory."""
    profiles = {}
    path = Path(directory)
    if path.exists():
        for json_file in path.glob("*.json"):
            profile = PrinterProfile.load(str(json_file))
            if profile:
                profiles[json_file.stem] = profile
    return profiles


def save_profile(profile: PrinterProfile, directory: str) -> bool:
    """Save a printer profile to directory."""
    path = Path(directory)
    path.mkdir(parents=True, exist_ok=True)
    file_path = path / f"{profile.name.lower().replace(' ', '_')}.json"
    return profile.save(str(file_path))