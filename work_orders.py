"""Chair work orders, component variants, and saved production recipes."""

from __future__ import annotations

import json
import logging
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, List

logger = logging.getLogger(__name__)

COMPONENT_NAMES = ("seat", "backrest", "legs", "fasteners")
MAX_ORDERS = 6

BASE_DEFECT_RATE: Dict[str, float] = {
    "seat": 0.05,
    "backrest": 0.05,
    "legs": 0.06,
    "fasteners": 0.04,
}

PART_CATALOG: Dict[str, Dict[str, float]] = {
    "seat": {
        "Standard Wood Seat": 1.0,
        "Padded Seat": 0.8,
        "Moulded Plastic Seat": 0.9,
    },
    "backrest": {
        "Slatted Backrest": 1.0,
        "Padded Backrest": 0.9,
        "Contoured Backrest": 0.8,
    },
    "legs": {
        "Solid Wood Legs": 1.0,
        "Steel Legs": 0.8,
        "Aluminium Legs": 0.9,
    },
    "fasteners": {
        "Standard Steel Screws": 1.0,
        "Reinforced Bolts": 0.7,
        "Stainless Fasteners": 0.8,
    },
}

DEFAULT_PARTS: Dict[str, str] = {
    "seat": "Standard Wood Seat",
    "backrest": "Slatted Backrest",
    "legs": "Solid Wood Legs",
    "fasteners": "Standard Steel Screws",
}

PRESETS_FILE = Path(__file__).with_name("chair_presets.json")
_BUILTIN_PRESETS: Dict[str, Dict[str, str]] = {
    "Standard Chair": dict(DEFAULT_PARTS),
    "Comfort Chair": {
        "seat": "Padded Seat",
        "backrest": "Padded Backrest",
        "legs": "Solid Wood Legs",
        "fasteners": "Reinforced Bolts",
    },
    "Outdoor Chair": {
        "seat": "Moulded Plastic Seat",
        "backrest": "Slatted Backrest",
        "legs": "Aluminium Legs",
        "fasteners": "Stainless Fasteners",
    },
}


def validate_parts(parts: Dict[str, str]) -> Dict[str, str]:
    """Return a complete validated copy of the selected component variants."""
    if not isinstance(parts, dict):
        raise ValueError("work-order parts must be a component-to-variant mapping")
    normalized = {}
    for component in COMPONENT_NAMES:
        variant = parts.get(component, DEFAULT_PARTS[component])
        if variant not in PART_CATALOG[component]:
            raise ValueError(f"Unknown {component} variant: {variant}")
        normalized[component] = variant
    return normalized


@dataclass
class WorkOrder:
    """One named chair batch and the component variants it should use."""

    order_number: int
    name: str
    quantity: int
    parts: Dict[str, str] = field(default_factory=lambda: dict(DEFAULT_PARTS))

    def __post_init__(self) -> None:
        if self.order_number < 1:
            raise ValueError("order_number must be positive")
        if not self.name.strip():
            raise ValueError("work-order name cannot be empty")
        if self.quantity < 1:
            raise ValueError("work-order quantity must be positive")
        self.parts = validate_parts(self.parts)

    def part(self, component: str) -> str:
        return self.parts[component]

    def defect_multiplier(self, component: str) -> float:
        return PART_CATALOG[component][self.part(component)]

    def multipliers(self) -> Dict[str, float]:
        return {name: self.defect_multiplier(name) for name in COMPONENT_NAMES}

    def parts_summary(self) -> str:
        return " | ".join(
            f"{name.title()}: {self.part(name)}" for name in COMPONENT_NAMES
        )


def load_presets() -> Dict[str, Dict[str, str]]:
    """Load saved chair recipes over the built-in choices."""
    presets = {name: dict(parts) for name, parts in _BUILTIN_PRESETS.items()}
    if not PRESETS_FILE.exists():
        return presets
    try:
        saved = json.loads(PRESETS_FILE.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        logger.exception("Could not read saved chair presets from %s", PRESETS_FILE)
        return presets
    if not isinstance(saved, dict):
        logger.warning("Ignoring invalid chair presets file: expected an object")
        return presets
    for name, parts in saved.items():
        if not isinstance(name, str) or not name.strip() or not isinstance(parts, dict):
            logger.warning("Ignoring invalid chair preset entry: %r", name)
            continue
        try:
            presets[name] = validate_parts(parts)
        except (ValueError, TypeError) as exc:
            logger.warning("Ignoring invalid chair preset %r: %s", name, exc)
    return presets


def save_preset(name: str, parts: Dict[str, str]) -> None:
    """Persist a named, validated chair recipe beside the application."""
    name = name.strip()
    if not name:
        raise ValueError("preset name cannot be empty")
    presets = load_presets()
    presets[name] = validate_parts(parts)
    PRESETS_FILE.write_text(
        json.dumps(presets, indent=2, ensure_ascii=False),
        encoding="utf-8",
    )


def delete_preset(name: str) -> None:
    """Remove a saved preset; built-in recipes remain available."""
    presets = load_presets()
    if name in _BUILTIN_PRESETS:
        raise ValueError("built-in chair presets cannot be deleted")
    if name in presets:
        del presets[name]
        PRESETS_FILE.write_text(json.dumps(presets, indent=2), encoding="utf-8")


def default_work_orders() -> List[WorkOrder]:
    """A small queue that demonstrates standard, comfort, and outdoor chairs."""
    presets = load_presets()
    return [
        WorkOrder(1, "Standard Chair", 10, presets["Standard Chair"]),
        WorkOrder(2, "Comfort Chair", 10, presets["Comfort Chair"]),
        WorkOrder(3, "Outdoor Chair", 10, presets["Outdoor Chair"]),
    ]
