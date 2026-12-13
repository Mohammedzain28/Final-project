"""MES tracking for chair work orders, production, rejects, and traceability."""

from __future__ import annotations

import copy
import threading
import textwrap
import unicodedata
from dataclasses import dataclass, field
from datetime import datetime, timezone
from enum import Enum
from pathlib import Path

from prod import Chair, Rejection
from work_orders import WorkOrder


class LineStatus(Enum):
    IDLE = "Idle"
    RUNNING = "Running"
    DONE = "Done"
    STOPPED = "Stopped"


@dataclass
class LineData:
    order_number: int
    name: str
    target: int
    parts: dict[str, str]
    produced: int = 0
    rejected: int = 0
    status: LineStatus = LineStatus.IDLE

    def yield_pct(self) -> float:
        total = self.produced + self.rejected
        return round(self.produced / total * 100, 1) if total else 0.0

    def target_met(self) -> bool:
        return self.target > 0 and self.produced >= self.target


class MES:
    """Thread-safe production history for the lifetime of the HMI session."""

    def __init__(self) -> None:
        self._lock = threading.RLock()
        self.lines: dict[int, LineData] = {}
        self.genealogy: list[Chair] = []
        self.rejections: list[Rejection] = []

    def configure(self, work_orders: list[WorkOrder]) -> None:
        with self._lock:
            order_numbers = [order.order_number for order in work_orders]
            if len(order_numbers) != len(set(order_numbers)):
                raise ValueError("Work-order numbers must be unique")
            for order in work_orders:
                existing = self.lines.get(order.order_number)
                if existing:
                    same_order = (
                        existing.name == order.name
                        and existing.target == order.quantity
                        and existing.parts == order.parts
                    )
                    if same_order:
                        continue
                    raise ValueError(f"Work order #{order.order_number} already exists")
                self.lines[order.order_number] = LineData(
                    order_number=order.order_number,
                    name=order.name,
                    target=order.quantity,
                    parts=dict(order.parts),
                )

    def set_target(self, order_number: int, target: int) -> None:
        if target < 1:
            raise ValueError("work-order target must be positive")
        with self._lock:
            self.lines[order_number].target = target

    def set_status(self, order_number: int, status: LineStatus) -> None:
        with self._lock:
            self.lines[order_number].status = status

    def record_produced(self, order_number: int, chair: Chair) -> bool:
        with self._lock:
            data = self.lines[order_number]
            if data.target_met():
                raise ValueError(f"Work order #{order_number} already met its target")
            data.produced += 1
            self.genealogy.append(copy.deepcopy(chair))
            if data.target_met():
                data.status = LineStatus.DONE
                return True
            return False

    def record_rejected(self, order_number: int, rejection: Rejection) -> None:
        with self._lock:
            self.lines[order_number].rejected += 1
            self.rejections.append(copy.deepcopy(rejection))

    def data(self, order_number: int) -> LineData:
        with self._lock:
            return copy.deepcopy(self.lines[order_number])

    def totals(self) -> tuple[int, int]:
        with self._lock:
            return (
                sum(line.produced for line in self.lines.values()),
                sum(line.rejected for line in self.lines.values()),
            )

    def report_snapshot(self) -> dict:
        with self._lock:
            orders = [copy.deepcopy(line) for line in self.lines.values()]
            chairs = copy.deepcopy(self.genealogy)
            rejections = copy.deepcopy(self.rejections)
        return {
            "orders": orders,
            "chairs": chairs,
            "rejections": rejections,
            "produced": sum(line.produced for line in orders),
            "rejected": sum(line.rejected for line in orders),
        }


def _pdf_safe_text(value: object) -> str:
    text = unicodedata.normalize("NFKD", str(value))
    text = text.encode("ascii", "replace").decode("ascii")
    return text.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")


def write_production_report(
    path: str | Path,
    snapshot: dict,
    runtime_seconds: float = 0.0,
) -> None:
    """Write a dependency-free, multi-page PDF of all production in the session."""
    generated = datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds")
    produced = snapshot["produced"]
    rejected = snapshot["rejected"]
    total = produced + rejected
    yield_pct = produced / total * 100 if total else 0.0
    runtime = max(0, int(runtime_seconds))
    hours, remainder = divmod(runtime, 3600)
    minutes, seconds = divmod(remainder, 60)

    lines = [
        "CHAIR PRODUCTION REPORT",
        f"Generated: {generated}",
        f"Production runtime: {hours:02d}:{minutes:02d}:{seconds:02d}",
        "",
        "OVERALL SUMMARY",
        f"Good chairs shipped: {produced}",
        f"Rejected parts / chairs: {rejected}",
        f"First-pass yield: {yield_pct:.1f}%",
        f"Work orders: {len(snapshot['orders'])}",
        "",
        "WORK ORDER SUMMARY",
    ]
    for order in snapshot["orders"]:
        lines.extend(
            [
                f"Order #{order.order_number} - {order.name}",
                f"  Status: {order.status.value}; target: {order.target}; "
                f"shipped: {order.produced}; rejected: {order.rejected}; "
                f"yield: {order.yield_pct():.1f}%",
                f"  Components: {'; '.join(f'{name}: {variant}' for name, variant in order.parts.items())}",
            ]
        )
    if not snapshot["orders"]:
        lines.append("No work orders were configured.")

    lines.extend(["", "REJECTION HISTORY"])
    for item in snapshot["rejections"]:
        lines.append(
            f"{item.timestamp.astimezone().isoformat(timespec='seconds')} | "
            f"Order #{item.order_number} {item.order_name} | "
            f"{item.item} | {item.station} | {item.reason}"
        )
    if not snapshot["rejections"]:
        lines.append("No rejected items.")

    lines.extend(["", "CHAIR TRACEABILITY / GENEALOGY"])
    for chair in snapshot["chairs"]:
        lines.append(
            f"Chair #{chair.serial} | Order #{chair.order_number} {chair.order_name} | "
            f"{chair.timestamp.astimezone().isoformat(timespec='seconds')}"
        )
        for component_name, component in chair.components.items():
            lines.append(
                f"  {component_name.title()} #{component.serial} | "
                f"{component.variant} | {component.machine} | "
                f"{component.timestamp.astimezone().isoformat(timespec='seconds')}"
            )
    if not snapshot["chairs"]:
        lines.append("No chairs have been shipped.")

    wrapped = []
    for line in lines:
        wrapped.extend(textwrap.wrap(line, width=96) or [""])
    page_lines = [wrapped[i : i + 48] for i in range(0, len(wrapped), 48)] or [[]]

    object_count = 3 + 2 * len(page_lines)
    font_id = object_count
    objects: list[bytes] = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        (
            f"<< /Type /Pages /Kids "
            f"[{' '.join(f'{3 + 2 * i} 0 R' for i in range(len(page_lines)))}] "
            f"/Count {len(page_lines)} >>"
        ).encode("ascii"),
    ]
    for page_index, page in enumerate(page_lines):
        page_id = 3 + 2 * page_index
        content_id = page_id + 1
        commands = ["BT", "/F1 9 Tf", "50 755 Td", "13 TL"]
        for line in page:
            commands.append(f"({_pdf_safe_text(line)}) Tj")
            commands.append("T*")
        commands.append("ET")
        stream = "\n".join(commands).encode("ascii")
        objects.extend(
            [
                (
                    f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] "
                    f"/Resources << /Font << /F1 {font_id} 0 R >> >> "
                    f"/Contents {content_id} 0 R >>"
                ).encode("ascii"),
                (
                    f"<< /Length {len(stream)} >>\nstream\n".encode("ascii")
                    + stream
                    + b"\nendstream"
                ),
            ]
        )
    objects.append(b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>")

    pdf = bytearray(b"%PDF-1.4\n%\xe2\xe3\xcf\xd3\n")
    offsets = [0]
    for object_id, body in enumerate(objects, start=1):
        offsets.append(len(pdf))
        pdf.extend(f"{object_id} 0 obj\n".encode("ascii"))
        pdf.extend(body)
        pdf.extend(b"\nendobj\n")
    xref_offset = len(pdf)
    pdf.extend(f"xref\n0 {len(objects) + 1}\n".encode("ascii"))
    pdf.extend(b"0000000000 65535 f \n")
    for offset in offsets[1:]:
        pdf.extend(f"{offset:010d} 00000 n \n".encode("ascii"))
    pdf.extend(
        (
            f"trailer\n<< /Size {len(objects) + 1} /Root 1 0 R >>\n"
            f"startxref\n{xref_offset}\n%%EOF\n"
        ).encode("ascii")
    )
    Path(path).write_bytes(pdf)
