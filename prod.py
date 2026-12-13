"""Backend simulation for a four-part chair production line."""

from __future__ import annotations

import random
import threading
from abc import ABC, abstractmethod
from collections import deque
from dataclasses import dataclass, field
from datetime import datetime, timezone
from enum import Enum, auto
from typing import Callable, Deque

from work_orders import BASE_DEFECT_RATE, DEFAULT_PARTS, PART_CATALOG


class Quality(Enum):
    OK = auto()
    DEFECTIVE = auto()


@dataclass(frozen=True)
class Component:
    name: str
    serial: int
    quality: Quality = Quality.OK
    defect_reason: str = ""
    variant: str = ""
    machine: str = ""
    timestamp: datetime = field(default_factory=lambda: datetime.now(timezone.utc))


@dataclass
class Chair:
    serial: int
    components: dict[str, Component] = field(default_factory=dict)
    quality: Quality = Quality.OK
    defect_reason: str = ""
    packaged: bool = False
    order_number: int = 0
    order_name: str = "Production run"
    timestamp: datetime = field(default_factory=lambda: datetime.now(timezone.utc))

    def is_complete(self) -> bool:
        return set(self.components) == set(ProductionLine.COMPONENT_NAMES)


@dataclass(frozen=True)
class Rejection:
    item: str
    station: str
    reason: str
    order_number: int = 0
    order_name: str = "Production run"
    timestamp: datetime = field(default_factory=lambda: datetime.now(timezone.utc))


class Station(ABC):
    def __init__(self, name: str, defect_rate: float = 0.0) -> None:
        if not 0.0 <= defect_rate <= 1.0:
            raise ValueError("defect_rate must be between 0 and 1")
        self.name = name
        self.defect_rate = defect_rate
        self.processed = 0
        self.rejected = 0

    @abstractmethod
    def process(self, item):
        raise NotImplementedError


class ComponentMaker(Station):
    DEFECT_REASONS = {
        "seat": "Seat dimensions out of tolerance",
        "backrest": "Backrest drilling misaligned",
        "legs": "Leg length mismatch",
        "fasteners": "Fastener thread damaged",
    }

    def __init__(
        self, component_name: str, defect_rate: float, variant: str
    ) -> None:
        super().__init__(f"Make {component_name}", defect_rate)
        self.component_name = component_name
        self.variant = variant
        self._serial = 0

    def process(self, _item=None) -> Component:
        self._serial += 1
        self.processed += 1
        defective = random.random() < self.defect_rate
        return Component(
            name=self.component_name,
            serial=self._serial,
            quality=Quality.DEFECTIVE if defective else Quality.OK,
            defect_reason=(
                self.DEFECT_REASONS[self.component_name] if defective else ""
            ),
            variant=self.variant,
            machine=self.name,
        )


class QualityControl(Station):
    def process(self, item: Component) -> Component | None:
        self.processed += 1
        if item.quality is Quality.DEFECTIVE:
            self.rejected += 1
            return None
        return item


class AssemblyStation(Station):
    def __init__(self, defect_rate: float) -> None:
        super().__init__("Chair assembly", defect_rate)
        self._serial = 0

    def process(
        self,
        parts: dict[str, Component],
        order_number: int = 0,
        order_name: str = "Production run",
    ) -> Chair:
        self._serial += 1
        self.processed += 1
        defective = random.random() < self.defect_rate
        return Chair(
            serial=self._serial,
            components=parts,
            quality=Quality.DEFECTIVE if defective else Quality.OK,
            defect_reason="Loose or misaligned frame joints" if defective else "",
            order_number=order_number,
            order_name=order_name,
        )


class FinalInspection(Station):
    def process(self, chair: Chair) -> Chair | None:
        self.processed += 1
        if not chair.is_complete() or chair.quality is Quality.DEFECTIVE:
            self.rejected += 1
            return None
        return chair


class Packaging(Station):
    def __init__(self) -> None:
        super().__init__("Packaging")

    def process(self, chair: Chair) -> Chair:
        self.processed += 1
        chair.packaged = True
        return chair


StageCallback = Callable[[str, str], None]
RejectCallback = Callable[[Rejection], None]


class ProductionLine:
    """Produce complete chairs until stopped, recording defects and rejects."""

    COMPONENT_NAMES = ("seat", "backrest", "legs", "fasteners")

    def __init__(
        self,
        component_defect_rate: float | None = None,
        assembly_defect_rate: float = 0.02,
        *,
        stage_callback: StageCallback | None = None,
        reject_callback: RejectCallback | None = None,
        stop_event: threading.Event | None = None,
        stage_delay: float = 0.0,
        component_variants: dict[str, str] | None = None,
        defect_multipliers: dict[str, float] | None = None,
        order_number: int = 0,
        order_name: str = "Production run",
    ) -> None:
        if stage_delay < 0:
            raise ValueError("stage_delay cannot be negative")
        if component_defect_rate is not None and not 0 <= component_defect_rate <= 1:
            raise ValueError("component_defect_rate must be between 0 and 1")
        variants = dict(DEFAULT_PARTS)
        if component_variants:
            variants.update(component_variants)
        multipliers = {name: 1.0 for name in self.COMPONENT_NAMES}
        if defect_multipliers:
            multipliers.update(defect_multipliers)
        if set(variants) != set(self.COMPONENT_NAMES):
            raise ValueError("component_variants must contain exactly the chair parts")
        if set(multipliers) != set(self.COMPONENT_NAMES):
            raise ValueError("defect_multipliers must contain exactly the chair parts")
        for name, variant in variants.items():
            if variant not in PART_CATALOG[name]:
                raise ValueError(f"Unknown {name} variant: {variant}")
        if any(value < 0 for value in multipliers.values()):
            raise ValueError("defect multipliers cannot be negative")

        self.makers = {}
        for name in self.COMPONENT_NAMES:
            base_rate = (
                BASE_DEFECT_RATE[name]
                if component_defect_rate is None
                else component_defect_rate
            )
            rate = min(1.0, base_rate * multipliers[name])
            self.makers[name] = ComponentMaker(name, rate, variants[name])
        self.qcs = {
            name: QualityControl(f"QC {name}")
            for name in self.COMPONENT_NAMES
        }
        self.bins: dict[str, Deque[Component]] = {
            name: deque() for name in self.COMPONENT_NAMES
        }
        self.assembly = AssemblyStation(assembly_defect_rate)
        self.final_qc = FinalInspection("Final inspection")
        self.packaging = Packaging()
        self.shipped: list[Chair] = []
        self.rejections: list[Rejection] = []
        self._stage_callback = stage_callback
        self._reject_callback = reject_callback
        self._stop_event = stop_event or threading.Event()
        self._stage_delay = stage_delay
        self.order_number = order_number
        self.order_name = order_name

    def _visit(self, stage: str, component: str = "chair") -> bool:
        if self._stop_event.is_set():
            return False
        if self._stage_callback is not None:
            self._stage_callback(stage, component)
        if self._stage_delay and self._stop_event.wait(self._stage_delay):
            return False
        return not self._stop_event.is_set()

    def _reject(self, rejection: Rejection) -> None:
        self.rejections.append(rejection)
        if self._reject_callback is not None:
            self._reject_callback(rejection)

    def produce_one(self) -> Chair | None:
        """Build one chair; return None if rejected or stopped."""
        for name in self.COMPONENT_NAMES:
            while not self.bins[name]:
                if not self._visit(f"make_{name}", name):
                    return None
                component = self.makers[name].process()

                if not self._visit(f"qc_{name}", name):
                    return None
                inspected = self.qcs[name].process(component)
                if inspected is None:
                    self._reject(
                        Rejection(
                            item=f"{name.title()} #{component.serial}",
                            station=f"QC {name}",
                            reason=component.defect_reason,
                            order_number=self.order_number,
                            order_name=self.order_name,
                        )
                    )
                    continue
                self.bins[name].append(inspected)
                if not self._visit(f"bin_{name}", name):
                    return None

        parts: dict[str, Component] = {}
        for name in self.COMPONENT_NAMES:
            parts[name] = self.bins[name].popleft()

        if not self._visit("assembly"):
            return None
        chair = self.assembly.process(parts, self.order_number, self.order_name)

        if not self._visit("final_qc"):
            return None
        inspected_chair = self.final_qc.process(chair)
        if inspected_chair is None:
            self._reject(
                Rejection(
                    item=f"Chair #{chair.serial}",
                    station="Final inspection",
                    reason=chair.defect_reason or "Chair is missing a component",
                    order_number=self.order_number,
                    order_name=self.order_name,
                )
            )
            return None

        if not self._visit("packaging"):
            return None
        packaged = self.packaging.process(inspected_chair)
        self.shipped.append(packaged)
        self._visit("shipped")
        return packaged

    def run(self, target: int) -> list[Chair]:
        """Produce up to target good chairs; rejected units are retried."""
        if target < 0:
            raise ValueError("target cannot be negative")
        while len(self.shipped) < target and not self._stop_event.is_set():
            self.produce_one()
        return self.shipped

    @property
    def total_rejects(self) -> int:
        return len(self.rejections)

    def station_report(self) -> list[Station]:
        return [
            *self.makers.values(),
            *self.qcs.values(),
            self.assembly,
            self.final_qc,
            self.packaging,
        ]


if __name__ == "__main__":
    line = ProductionLine()
    line.run(target=5)
    print(f"Shipped chairs: {len(line.shipped)}")
    print(f"Rejected items: {line.total_rejects}")
    for rejection in line.rejections:
        print(f"{rejection.item} at {rejection.station}: {rejection.reason}")
