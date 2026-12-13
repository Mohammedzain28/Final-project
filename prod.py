"""Backend simulation for a four-part chair production line."""

from __future__ import annotations

import random
import threading
from abc import ABC, abstractmethod
from collections import deque
from dataclasses import dataclass, field
from enum import Enum, auto
from typing import Callable, Deque


class Quality(Enum):
    OK = auto()
    DEFECTIVE = auto()


@dataclass(frozen=True)
class Component:
    name: str
    serial: int
    quality: Quality = Quality.OK
    defect_reason: str = ""


@dataclass
class Chair:
    serial: int
    components: dict[str, Component] = field(default_factory=dict)
    quality: Quality = Quality.OK
    defect_reason: str = ""
    packaged: bool = False

    def is_complete(self) -> bool:
        return set(self.components) == set(ProductionLine.COMPONENT_NAMES)


@dataclass(frozen=True)
class Rejection:
    item: str
    station: str
    reason: str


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
        "seat": "Seat dimensions or surface finish out of tolerance",
        "backrest": "Backrest drilling misaligned",
        "legs": "Leg length mismatch",
        "fasteners": "Fastener thread damaged",
    }

    def __init__(self, component_name: str, defect_rate: float) -> None:
        super().__init__(f"Make {component_name}", defect_rate)
        self.component_name = component_name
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

    def process(self, parts: dict[str, Component]) -> Chair:
        self._serial += 1
        self.processed += 1
        defective = random.random() < self.defect_rate
        return Chair(
            serial=self._serial,
            components=parts,
            quality=Quality.DEFECTIVE if defective else Quality.OK,
            defect_reason="Loose or misaligned chair frame joints" if defective else "",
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
        component_defect_rate: float = 0.05,
        assembly_defect_rate: float = 0.02,
        *,
        stage_callback: StageCallback | None = None,
        reject_callback: RejectCallback | None = None,
        stop_event: threading.Event | None = None,
        stage_delay: float = 0.0,
    ) -> None:
        if stage_delay < 0:
            raise ValueError("stage_delay cannot be negative")
        self.makers = {
            name: ComponentMaker(name, component_defect_rate)
            for name in self.COMPONENT_NAMES
        }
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
        chair = self.assembly.process(parts)

        if not self._visit("final_qc"):
            return None
        inspected_chair = self.final_qc.process(chair)
        if inspected_chair is None:
            self._reject(
                Rejection(
                    item=f"Chair #{chair.serial}",
                    station="Final inspection",
                    reason=chair.defect_reason or "Chair is missing a component",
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
