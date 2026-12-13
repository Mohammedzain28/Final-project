"""Tkinter operator HMI for the chair production line."""

from __future__ import annotations

import logging
import os
import queue
import random
import threading
import time
import tkinter as tk
from datetime import datetime, timezone
from tkinter import filedialog, messagebox, simpledialog, ttk

from mes import LineStatus, MES, write_production_report
from prod import ProductionLine, Rejection
from work_orders import (
    COMPONENT_NAMES,
    DEFAULT_PARTS,
    MAX_ORDERS,
    PART_CATALOG,
    WorkOrder,
    default_work_orders,
    load_presets,
    save_preset,
)

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(name)s: %(message)s",
)
logger = logging.getLogger(__name__)


class InfluxDBWriter(threading.Thread):
    """Write HMI snapshots off the UI thread when InfluxDB is available."""

    def __init__(self) -> None:
        super().__init__(daemon=True, name="InfluxDBWriter")
        self._queue: queue.Queue[dict | None] = queue.Queue(maxsize=120)
        self._accepting = threading.Event()
        self._stop_event = threading.Event()

    def push(self, data: dict) -> None:
        if not self._accepting.is_set():
            return
        try:
            self._queue.put_nowait(data)
        except queue.Full:
            logger.warning("InfluxDB telemetry queue is full; dropping a data point")

    def stop(self) -> None:
        self._accepting.clear()
        self._stop_event.set()
        try:
            self._queue.put_nowait(None)
        except queue.Full:
            pass

    def run(self) -> None:
        try:
            from influxdb_client import InfluxDBClient, Point
            from influxdb_client.client.write_api import SYNCHRONOUS
        except ImportError:
            logger.warning(
                "InfluxDB telemetry disabled: install with "
                "'python -m pip install influxdb-client'"
            )
            return

        url = os.getenv("INFLUX_URL", "http://localhost:8086")
        token = os.getenv("INFLUX_TOKEN", "chair-demo-token")
        org = os.getenv("INFLUX_ORG", "chair-factory")
        bucket = os.getenv("INFLUX_BUCKET", "factory")
        try:
            client = InfluxDBClient(url=url, token=token, org=org, timeout=3000)
            write_api = client.write_api(write_options=SYNCHRONOUS)
        except Exception:
            logger.exception("Could not initialize the InfluxDB telemetry client")
            return

        try:
            self._accepting.set()
            while not self._stop_event.is_set():
                try:
                    data = self._queue.get(timeout=0.25)
                except queue.Empty:
                    continue
                if data is None:
                    break
                point = (
                    Point("chair_line")
                    .tag("line", "A")
                    .field("chairs_produced", int(data["chairs_produced"]))
                    .field("rejects", int(data["rejects"]))
                    .field("defect_rate", float(data["defect_rate"]))
                    .field("state", str(data["state"]))
                    .time(datetime.now(timezone.utc))
                )
                try:
                    write_api.write(bucket=bucket, org=org, record=point)
                except Exception:
                    logger.exception("Could not write chair-line telemetry to InfluxDB")
        finally:
            self._accepting.clear()
            client.close()


# ── Theme ────────────────────────────────────────────────────────────────────
BG = "#0b1120"
SURFACE = "#131c2e"
SURFACE_2 = "#1c2840"
BORDER = "#26334d"
FG = "#e6edf7"
MUTED = "#8b9bb4"
SUBTLE = "#5b6b86"
ACCENT = "#38bdf8"
ACCENT_DIM = "#0c3a52"
GREEN = "#22c55e"
GREEN_HOVER = "#16a34a"
RED = "#ef4444"
RED_HOVER = "#dc2626"
RED_DIM = "#4a1620"
AMBER = "#f59e0b"
BLUE = "#3b82f6"
BLUE_HOVER = "#2563eb"
DISABLED_BG = "#1f2a3f"
DISABLED_FG = "#4b5a75"

FONT = "Segoe UI"

COMPONENTS = ("seat", "backrest", "legs", "fasteners")
COMPONENT_COLORS = {
    "seat": "#60a5fa",
    "backrest": "#c084fc",
    "legs": "#34d399",
    "fasteners": "#fb923c",
}
MAIN_LINE = (
    ("assembly", "Assembly"),
    ("final_qc", "Final QC"),
    ("packaging", "Packaging"),
    ("shipped", "Shipped"),
)
COLUMN_TITLES = ("FABRICATE", "INSPECT", "BUFFER", "ASSEMBLE", "VERIFY", "PACK", "SHIP")

STAGES = {
    "make_seat": "Making seat",
    "qc_seat": "Inspecting seat",
    "bin_seat": "Seat buffered",
    "make_backrest": "Making backrest",
    "qc_backrest": "Inspecting backrest",
    "bin_backrest": "Backrest buffered",
    "make_legs": "Making chair legs",
    "qc_legs": "Inspecting legs",
    "bin_legs": "Legs buffered",
    "make_fasteners": "Preparing fasteners",
    "qc_fasteners": "Inspecting fasteners",
    "bin_fasteners": "Fasteners buffered",
    "assembly": "Assembling chair",
    "final_qc": "Final inspection",
    "packaging": "Packaging chair",
    "shipped": "Chair ready to ship",
}
STATUS_COLORS = {
    "idle": MUTED,
    "running": GREEN,
    "stopping": AMBER,
    "stopped": AMBER,
    "fault": RED,
}

EVENT_STAGE = "stage"
EVENT_REJECT = "reject"
EVENT_PRODUCT = "product"
EVENT_STATUS = "status"
EVENT_STOPPED = "stopped"
EVENT_ERROR = "error"
EVENT_ORDER_STARTED = "order_started"
EVENT_ORDER_FINISHED = "order_finished"
STAGE_DELAY = 0.35
FLASH_MS = 700


class FlatButton(tk.Label):
    """A flat, hoverable button that looks the same on every platform."""

    def __init__(
        self,
        parent: tk.Misc,
        text: str,
        color: str,
        hover: str,
        command,
        *,
        enabled: bool = True,
    ) -> None:
        super().__init__(
            parent,
            text=text,
            font=(FONT, 11, "bold"),
            padx=26,
            pady=11,
            bd=0,
        )
        self._color = color
        self._hover = hover
        self._command = command
        self._enabled = enabled
        self.bind("<Enter>", lambda _e: self._enabled and self.configure(bg=self._hover))
        self.bind("<Leave>", lambda _e: self._enabled and self.configure(bg=self._color))
        self.bind("<ButtonRelease-1>", self._on_click)
        self.set_enabled(enabled)

    def _on_click(self, _event) -> None:
        if self._enabled:
            self._command()

    def set_enabled(self, enabled: bool) -> None:
        self._enabled = enabled
        self.configure(
            bg=self._color if enabled else DISABLED_BG,
            fg="#ffffff" if enabled else DISABLED_FG,
            cursor="hand2" if enabled else "arrow",
        )


def _round_rect(canvas: tk.Canvas, x1, y1, x2, y2, r, **kw) -> int:
    pts = [
        x1 + r, y1, x2 - r, y1, x2, y1, x2, y1 + r,
        x2, y2 - r, x2, y2, x2 - r, y2, x1 + r, y2,
        x1, y2, x1, y2 - r, x1, y1 + r, x1, y1,
    ]
    return canvas.create_polygon(pts, smooth=True, **kw)


class WorkOrderRow:
    """Editable chair build specification in the work-order dialog."""

    def __init__(
        self,
        parent: tk.Widget,
        number: int,
        order: WorkOrder,
        preset_saved,
    ) -> None:
        self.frame = tk.Frame(parent, bg=SURFACE_2, padx=10, pady=8)
        self.frame.pack(fill="x", pady=4)
        self._preset_saved = preset_saved
        top = tk.Frame(self.frame, bg=SURFACE_2)
        top.pack(fill="x")
        tk.Label(
            top, text=f"Order {number}", bg=SURFACE_2, fg=ACCENT,
            font=(FONT, 10, "bold"), width=11, anchor="w",
        ).pack(side="left")
        tk.Label(top, text="Name", bg=SURFACE_2, fg=MUTED, font=(FONT, 9)).pack(side="left")
        self.name_var = tk.StringVar(value=order.name)
        tk.Entry(top, textvariable=self.name_var, width=24).pack(side="left", padx=(5, 16))
        tk.Label(top, text="Quantity", bg=SURFACE_2, fg=MUTED, font=(FONT, 9)).pack(side="left")
        self.quantity_var = tk.StringVar(value=str(order.quantity))
        tk.Entry(top, textvariable=self.quantity_var, width=8).pack(side="left", padx=5)

        parts = tk.Frame(self.frame, bg=SURFACE_2)
        parts.pack(fill="x", pady=(7, 0))
        self.part_vars: dict[str, tk.StringVar] = {}
        for column, component in enumerate(COMPONENT_NAMES):
            part_box = tk.Frame(parts, bg=SURFACE_2)
            part_box.grid(row=0, column=column, sticky="ew", padx=(0, 10))
            parts.columnconfigure(column, weight=1)
            tk.Label(
                part_box, text=component.title(), bg=SURFACE_2, fg=MUTED,
                font=(FONT, 8, "bold"),
            ).pack(anchor="w")
            value = tk.StringVar(value=order.part(component))
            ttk.Combobox(
                part_box,
                textvariable=value,
                values=tuple(PART_CATALOG[component]),
                state="readonly",
                width=22,
            ).pack(fill="x", pady=(2, 0))
            self.part_vars[component] = value

        recipe = tk.Frame(self.frame, bg=SURFACE_2)
        recipe.pack(fill="x", pady=(7, 0))
        tk.Label(
            recipe, text="Recipe", bg=SURFACE_2, fg=MUTED, font=(FONT, 9)
        ).pack(side="left")
        self.preset_var = tk.StringVar()
        self.preset_box = ttk.Combobox(
            recipe,
            textvariable=self.preset_var,
            values=tuple(sorted(load_presets())),
            state="readonly",
            width=24,
        )
        self.preset_box.pack(side="left", padx=6)
        tk.Button(recipe, text="Load", command=self._load_preset).pack(side="left")
        tk.Button(recipe, text="Save recipe", command=self._save_preset).pack(
            side="left", padx=5
        )

    def _load_preset(self) -> None:
        name = self.preset_var.get()
        if not name:
            return
        preset = load_presets().get(name)
        if preset:
            for component, variable in self.part_vars.items():
                variable.set(preset[component])

    def _save_preset(self) -> None:
        name = simpledialog.askstring(
            "Save chair recipe",
            "Enter a name for this component combination:",
            parent=self.frame.winfo_toplevel(),
        )
        if not name:
            return
        try:
            save_preset(name, {name: variable.get() for name, variable in self.part_vars.items()})
        except (OSError, ValueError) as exc:
            messagebox.showerror("Could not save recipe", str(exc), parent=self.frame)
            return
        self._preset_saved()
        self.preset_var.set(name.strip())

    def to_work_order(self, order_number: int) -> WorkOrder:
        try:
            quantity = int(self.quantity_var.get())
        except ValueError as exc:
            raise ValueError(f"Order {order_number}: quantity must be a whole number") from exc
        return WorkOrder(
            order_number=order_number,
            name=self.name_var.get().strip(),
            quantity=quantity,
            parts={name: variable.get() for name, variable in self.part_vars.items()},
        )

    def destroy(self) -> None:
        self.frame.destroy()


class WorkOrderDialog(tk.Toplevel):
    """Configure the queued chair batches and save reusable part recipes."""

    def __init__(self, parent: tk.Widget, orders: list[WorkOrder], on_apply) -> None:
        super().__init__(parent)
        self.title("Chair work orders")
        self.configure(bg=BG)
        self.geometry("1240x850")
        self.minsize(1000, 600)
        self.transient(parent)
        self.grab_set()
        self._on_apply = on_apply
        self._rows: list[WorkOrderRow] = []

        tk.Label(
            self, text="WORK ORDER QUEUE", bg=BG, fg=ACCENT,
            font=(FONT, 15, "bold"),
        ).pack(anchor="w", padx=18, pady=(14, 2))
        tk.Label(
            self,
            text="Choose chair variants and quantities. Work orders run in the listed order.",
            bg=BG, fg=MUTED, font=(FONT, 10),
        ).pack(anchor="w", padx=18, pady=(0, 10))

        count_row = tk.Frame(self, bg=BG)
        count_row.pack(fill="x", padx=18, pady=(0, 8))
        tk.Label(count_row, text="Number of orders", bg=BG, fg=FG).pack(side="left")
        self._count_var = tk.StringVar(value=str(max(1, len(orders))))
        tk.Spinbox(
            count_row, from_=1, to=MAX_ORDERS, width=4,
            textvariable=self._count_var, command=self._resize_rows,
        ).pack(side="left", padx=8)
        tk.Button(count_row, text="Apply count", command=self._resize_rows).pack(side="left")

        self._rows_frame = tk.Frame(self, bg=BG, padx=18)
        self._rows_frame.pack(fill="both", expand=True)
        for order in orders or [WorkOrder(1, "Standard Chair", 10)]:
            self._add_row(order)

        actions = tk.Frame(self, bg=BG, pady=12)
        actions.pack()
        tk.Button(
            actions, text="Apply work orders", command=self._apply,
            bg=GREEN, fg="#ffffff", padx=12, pady=7,
        ).pack(side="left", padx=5)
        tk.Button(actions, text="Cancel", command=self.destroy, padx=12, pady=7).pack(
            side="left", padx=5
        )

    def _add_row(self, order: WorkOrder) -> None:
        self._rows.append(
            WorkOrderRow(self._rows_frame, len(self._rows) + 1, order, self._refresh_presets)
        )

    def _refresh_presets(self) -> None:
        names = tuple(sorted(load_presets()))
        for row in self._rows:
            row.preset_box.configure(values=names)

    def _resize_rows(self) -> None:
        try:
            count = max(1, min(MAX_ORDERS, int(self._count_var.get())))
        except ValueError:
            count = len(self._rows)
        self._count_var.set(str(count))
        while len(self._rows) < count:
            number = len(self._rows) + 1
            self._add_row(WorkOrder(number, f"Chair Order {number}", 10))
        while len(self._rows) > count:
            self._rows.pop().destroy()

    def _apply(self) -> None:
        try:
            orders = [row.to_work_order(i) for i, row in enumerate(self._rows, start=1)]
        except ValueError as exc:
            messagebox.showerror("Invalid work order", str(exc), parent=self)
            return
        self._on_apply(orders)
        self.destroy()


class ChairLineHMI(tk.Tk):
    def __init__(self) -> None:
        super().__init__()
        self.title("Chair MES | Manufacturing Execution System")
        self.configure(bg=BG)
        self.geometry("1360x1040")
        self.minsize(1080, 820)
        self._events: queue.Queue[dict] = queue.Queue()
        self._stop_event = threading.Event()
        self._worker: threading.Thread | None = None
        self._running = False
        self._faulted = False
        self._closed = False
        self._mes = MES()
        self._next_order_number = 1
        self._configured_orders = self._allocate_order_numbers(default_work_orders())
        self._pending_orders = list(self._configured_orders)
        self._current_order: WorkOrder | None = None
        self._produced, self._rejects = self._mes.totals()
        self._run_seconds = 0.0
        self._run_started: float | None = None
        self._active_stage: str | None = None
        self._flashing: dict[str, str] = {}
        self._stage_items: dict[str, tuple[int, int]] = {}
        self._influx = InfluxDBWriter()
        self._influx.start()

        self._build_ui()
        self.protocol("WM_DELETE_WINDOW", self._close)
        self.after(50, self._poll_events)
        self.after(500, self._tick)

    # ── Layout ───────────────────────────────────────────────────────────────
    def _build_ui(self) -> None:
        self._build_header()

        content = tk.Frame(self, bg=BG, padx=28, pady=20)
        content.pack(fill="both", expand=True)

        self._build_kpis(content)
        self._build_controls(content)
        self._build_queue_summary(content)
        self._build_pipeline(content)
        self._build_log(content)

    def _build_header(self) -> None:
        header = tk.Frame(self, bg=SURFACE, padx=28, pady=16)
        header.pack(fill="x")
        tk.Frame(self, bg=BORDER, height=1).pack(fill="x")

        titles = tk.Frame(header, bg=SURFACE)
        titles.pack(side="left")
        tk.Label(
            titles, text="Chair Production Line", bg=SURFACE, fg=FG,
            font=(FONT, 19, "bold"),
        ).pack(anchor="w")
        tk.Label(
            titles, text="Operator HMI  ·  Station 01", bg=SURFACE, fg=MUTED,
            font=(FONT, 10),
        ).pack(anchor="w")

        pill = tk.Frame(header, bg=SURFACE_2, padx=14, pady=7)
        pill.pack(side="right")
        self._status_dot = tk.Label(
            pill, text="●", bg=SURFACE_2, fg=MUTED, font=(FONT, 12)
        )
        self._status_dot.pack(side="left", padx=(0, 6))
        self._status_var = tk.StringVar(value="IDLE")
        self._status_label = tk.Label(
            pill, textvariable=self._status_var, bg=SURFACE_2, fg=FG,
            font=(FONT, 10, "bold"),
        )
        self._status_label.pack(side="left")

    def _card(self, parent: tk.Misc, **pack) -> tk.Frame:
        card = tk.Frame(
            parent, bg=SURFACE, highlightbackground=BORDER,
            highlightthickness=1, bd=0,
        )
        if pack:
            card.pack(**pack)
        return card

    def _section_title(self, parent: tk.Misc, text: str, bg: str = BG) -> tk.Label:
        label = tk.Label(parent, text=text, bg=bg, fg=MUTED, font=(FONT, 9, "bold"))
        return label

    def _build_kpis(self, parent: tk.Misc) -> None:
        row = tk.Frame(parent, bg=BG)
        row.pack(fill="x", pady=(0, 16))
        for col in range(4):
            row.columnconfigure(col, weight=1, uniform="kpi")

        self._produced_var = tk.StringVar(value="0")
        self._rejects_var = tk.StringVar(value="0")
        self._yield_var = tk.StringVar(value="—")
        self._rate_var = tk.StringVar(value="0.0")
        self._runtime_var = tk.StringVar(value="Run time 00:00:00")

        self._kpi_tile(row, 0, "GOOD CHAIRS", self._produced_var, GREEN, "Packaged & shipped")
        self._kpi_tile(row, 1, "REJECTED", self._rejects_var, RED, "Parts and chairs scrapped")
        self._kpi_tile(row, 2, "FIRST-PASS YIELD", self._yield_var, ACCENT, "Good ÷ total output")
        self._kpi_tile(row, 3, "THROUGHPUT / MIN", self._rate_var, AMBER, self._runtime_var)

    def _kpi_tile(
        self,
        parent: tk.Frame,
        col: int,
        label: str,
        value: tk.StringVar,
        color: str,
        caption: str | tk.StringVar,
    ) -> None:
        tile = self._card(parent)
        tile.grid(row=0, column=col, sticky="nsew", padx=(0 if col == 0 else 8, 0 if col == 3 else 8))
        tk.Frame(tile, bg=color, height=3).pack(fill="x")
        inner = tk.Frame(tile, bg=SURFACE, padx=18, pady=14)
        inner.pack(fill="both", expand=True)
        tk.Label(inner, text=label, bg=SURFACE, fg=MUTED, font=(FONT, 9, "bold")).pack(anchor="w")
        tk.Label(
            inner, textvariable=value, bg=SURFACE, fg=FG, font=(FONT, 28, "bold"),
        ).pack(anchor="w", pady=(2, 0))
        caption_kw = {"textvariable": caption} if isinstance(caption, tk.StringVar) else {"text": caption}
        tk.Label(inner, bg=SURFACE, fg=SUBTLE, font=(FONT, 9), **caption_kw).pack(anchor="w")

    def _build_controls(self, parent: tk.Misc) -> None:
        bar = self._card(parent, fill="x", pady=(0, 16))
        inner = tk.Frame(bar, bg=SURFACE, padx=18, pady=14)
        inner.pack(fill="x")

        self._start_button = FlatButton(inner, "▶  START", GREEN, GREEN_HOVER, self._start)
        self._start_button.pack(side="left", padx=(0, 10))
        self._stop_button = FlatButton(
            inner, "■  STOP", RED, RED_HOVER, self._stop, enabled=False
        )
        self._stop_button.pack(side="left", padx=(0, 10))
        self._reset_button = FlatButton(inner, "↺  RESET", BLUE, BLUE_HOVER, self._reset)
        self._reset_button.pack(side="left")
        self._orders_button = FlatButton(
            inner, "⚙  WORK ORDERS", ACCENT, BLUE_HOVER, self._configure_orders
        )
        self._orders_button.pack(side="left", padx=(10, 10))
        self._report_button = FlatButton(
            inner, "↓  PDF REPORT", GREEN, GREEN_HOVER, self._download_report
        )
        self._report_button.pack(side="left")

        step_box = tk.Frame(inner, bg=SURFACE)
        step_box.pack(side="right")
        tk.Label(
            step_box, text="CURRENT STEP", bg=SURFACE, fg=MUTED, font=(FONT, 9, "bold"),
        ).pack(anchor="e")
        self._step_var = tk.StringVar(value="Ready to start")
        tk.Label(
            step_box, textvariable=self._step_var, bg=SURFACE, fg=ACCENT,
            font=(FONT, 14, "bold"),
        ).pack(anchor="e")

    def _build_queue_summary(self, parent: tk.Misc) -> None:
        card = self._card(parent, fill="x", pady=(0, 16))
        inner = tk.Frame(card, bg=SURFACE, padx=18, pady=10)
        inner.pack(fill="x")
        tk.Label(
            inner, text="WORK ORDER QUEUE", bg=SURFACE, fg=MUTED,
            font=(FONT, 9, "bold"),
        ).pack(side="left")
        self._queue_summary_var = tk.StringVar()
        tk.Label(
            inner, textvariable=self._queue_summary_var, bg=SURFACE, fg=FG,
            font=(FONT, 10),
        ).pack(side="left", padx=12)
        self._update_queue_summary()

    def _build_pipeline(self, parent: tk.Misc) -> None:
        card = self._card(parent, fill="x", pady=(0, 16))
        head = tk.Frame(card, bg=SURFACE, padx=18, pady=12)
        head.pack(fill="x")
        self._section_title(head, "PROCESS FLOW", bg=SURFACE).pack(side="left")
        legend = tk.Frame(head, bg=SURFACE)
        legend.pack(side="right")
        for text, color in (("Active", ACCENT), ("Rejected", RED), ("Idle", SUBTLE)):
            tk.Label(legend, text="■", bg=SURFACE, fg=color, font=(FONT, 10)).pack(side="left")
            tk.Label(legend, text=text, bg=SURFACE, fg=MUTED, font=(FONT, 9)).pack(
                side="left", padx=(3, 12)
            )

        self._canvas = tk.Canvas(card, bg=SURFACE, height=230, highlightthickness=0, bd=0)
        self._canvas.pack(fill="x", padx=12, pady=(0, 12))
        self._canvas.bind("<Configure>", lambda _e: self._draw_pipeline())

    def _draw_pipeline(self) -> None:
        c = self._canvas
        c.delete("all")
        self._stage_items.clear()
        width = max(c.winfo_width(), 600)
        height = max(c.winfo_height(), 200)

        margin = 10
        top = 26
        cols = len(COLUMN_TITLES)
        col_w = (width - 2 * margin) / cols
        box_w = min(col_w * 0.78, 150)
        row_h = (height - top - margin) / len(COMPONENTS)
        box_h = min(row_h * 0.66, 40)
        center_y = top + (height - top - margin) / 2

        def col_x(i: int) -> float:
            return margin + col_w * i + col_w / 2

        for i, title in enumerate(COLUMN_TITLES):
            c.create_text(col_x(i), 10, text=title, fill=SUBTLE, font=(FONT, 8, "bold"))

        arrow = {"fill": BORDER, "width": 2, "arrow": "last", "arrowshape": (8, 9, 4)}
        join_x = col_x(2) + box_w / 2 + (col_w - box_w) / 2

        for row, name in enumerate(COMPONENTS):
            y = top + row_h * row + row_h / 2
            label = name.title()
            for col, prefix, text in (
                (0, "make", label),
                (1, "qc", f"QC {label}"),
                (2, "bin", "Buffer"),
            ):
                cx = col_x(col)
                w = box_w * (0.7 if prefix == "bin" else 1)
                self._stage_box(f"{prefix}_{name}", cx - w / 2, y - box_h / 2,
                                cx + w / 2, y + box_h / 2, text)
            # Component colour marker on the fabrication box.
            x0 = col_x(0) - box_w / 2
            c.create_oval(x0 + 9, y - 4, x0 + 17, y + 4, fill=COMPONENT_COLORS[name], outline="")

            c.create_line(col_x(0) + box_w / 2 + 3, y, col_x(1) - box_w / 2 - 3, y, **arrow)
            c.create_line(col_x(1) + box_w / 2 + 3, y, col_x(2) - box_w * 0.35 - 3, y, **arrow)
            c.create_line(col_x(2) + box_w * 0.35 + 3, y, join_x, y, join_x, center_y,
                          fill=BORDER, width=2)

        c.create_line(join_x, center_y, col_x(3) - box_w / 2 - 3, center_y, **arrow)

        main_h = box_h * 1.7
        for i, (stage, text) in enumerate(MAIN_LINE):
            cx = col_x(3 + i)
            self._stage_box(stage, cx - box_w / 2, center_y - main_h / 2,
                            cx + box_w / 2, center_y + main_h / 2, text, bold=True)
            if i < len(MAIN_LINE) - 1:
                c.create_line(cx + box_w / 2 + 3, center_y,
                              col_x(4 + i) - box_w / 2 - 3, center_y, **arrow)

        for stage in self._stage_items:
            self._style_stage(stage)

    def _stage_box(self, stage, x1, y1, x2, y2, text, *, bold=False) -> None:
        rect = _round_rect(self._canvas, x1, y1, x2, y2, 10, width=1.5)
        label = self._canvas.create_text(
            (x1 + x2) / 2, (y1 + y2) / 2, text=text,
            font=(FONT, 10 if bold else 9, "bold" if bold else "normal"),
        )
        self._stage_items[stage] = (rect, label)

    def _style_stage(self, stage: str) -> None:
        items = self._stage_items.get(stage)
        if items is None:
            return
        rect, label = items
        if stage in self._flashing:
            fill, outline, fg = RED_DIM, RED, "#ffffff"
        elif stage == self._active_stage:
            fill, outline, fg = ACCENT_DIM, ACCENT, "#ffffff"
        else:
            fill, outline, fg = SURFACE_2, BORDER, MUTED
        self._canvas.itemconfigure(rect, fill=fill, outline=outline)
        self._canvas.itemconfigure(label, fill=fg)

    def _set_active_stage(self, stage: str | None) -> None:
        previous, self._active_stage = self._active_stage, stage
        if previous:
            self._style_stage(previous)
        if stage:
            self._style_stage(stage)

    def _flash_stage(self, stage: str) -> None:
        if stage in self._flashing:
            self.after_cancel(self._flashing[stage])

        def clear() -> None:
            self._flashing.pop(stage, None)
            if not self._closed:
                self._style_stage(stage)

        self._flashing[stage] = self.after(FLASH_MS, clear)
        self._style_stage(stage)

    def _build_log(self, parent: tk.Misc) -> None:
        notebook = ttk.Notebook(parent)
        notebook.pack(fill="both", expand=True)
        defects_tab = tk.Frame(notebook, bg=SURFACE)
        genealogy_tab = tk.Frame(notebook, bg=SURFACE)
        notebook.add(defects_tab, text="Defect history")
        notebook.add(genealogy_tab, text="Chair traceability")
        defect_header = tk.Frame(defects_tab, bg=SURFACE, padx=14, pady=8)
        defect_header.pack(fill="x")
        tk.Label(
            defect_header,
            text="Rejected parts and chairs",
            bg=SURFACE,
            fg=FG,
            font=(FONT, 10, "bold"),
        ).pack(side="left")
        self._log_count_var = tk.StringVar(value="0 events")
        tk.Label(
            defect_header,
            textvariable=self._log_count_var,
            bg=SURFACE,
            fg=SUBTLE,
            font=(FONT, 9),
        ).pack(side="right")
        genealogy_header = tk.Frame(genealogy_tab, bg=SURFACE, padx=14, pady=8)
        genealogy_header.pack(fill="x")
        tk.Label(
            genealogy_header,
            text="Shipped chairs and their component genealogy",
            bg=SURFACE,
            fg=FG,
            font=(FONT, 10, "bold"),
        ).pack(anchor="w")
        style = ttk.Style(self)
        style.theme_use("clam")
        style.configure(
            "Chair.Treeview",
            background=SURFACE,
            foreground=FG,
            fieldbackground=SURFACE,
            bordercolor=SURFACE,
            borderwidth=0,
            rowheight=28,
            font=(FONT, 10),
        )
        style.map(
            "Chair.Treeview",
            background=[("selected", ACCENT_DIM)],
            foreground=[("selected", "#ffffff")],
        )
        style.configure(
            "Chair.Treeview.Heading",
            background=SURFACE_2,
            foreground=MUTED,
            bordercolor=BORDER,
            relief="flat",
            padding=(8, 6),
            font=(FONT, 9, "bold"),
        )
        style.map("Chair.Treeview.Heading", background=[("active", BORDER)])
        style.layout("Chair.Treeview", [("Treeview.treearea", {"sticky": "nswe"})])
        style.configure(
            "Chair.Vertical.TScrollbar",
            background=SURFACE_2,
            troughcolor=SURFACE,
            bordercolor=SURFACE,
            arrowcolor=MUTED,
            lightcolor=SURFACE_2,
            darkcolor=SURFACE_2,
            gripcount=0,
            relief="flat",
        )
        style.map(
            "Chair.Vertical.TScrollbar",
            background=[("active", BORDER), ("disabled", SURFACE), ("!disabled", SURFACE_2)],
            arrowcolor=[("disabled", SUBTLE)],
        )

        self._log = ttk.Treeview(
            defects_tab,
            columns=("order", "time", "item", "station", "reason"),
            show="headings",
            style="Chair.Treeview",
            height=7,
        )
        for col, title, width, stretch in (
            ("order", "Work order", 130, False),
            ("time", "Time", 150, False),
            ("item", "Item", 170, False),
            ("station", "Station", 180, False),
            ("reason", "Reason", 460, True),
        ):
            self._log.heading(col, text=title, anchor="w")
            self._log.column(col, width=width, anchor="w", stretch=stretch)
        log_scrollbar = ttk.Scrollbar(
            defects_tab, orient="vertical", command=self._log.yview,
            style="Chair.Vertical.TScrollbar",
        )
        self._log.configure(yscrollcommand=log_scrollbar.set)
        self._log.pack(side="left", fill="both", expand=True, padx=(12, 0), pady=12)
        log_scrollbar.pack(side="right", fill="y", padx=(0, 12), pady=12)
        self._log.tag_configure("odd", background=SURFACE)
        self._log.tag_configure("even", background="#162036")
        self._log.tag_configure("fault", foreground=RED)

        self._genealogy = ttk.Treeview(
            genealogy_tab,
            columns=("variant", "machine", "timestamp"),
            show="tree headings",
            style="Chair.Treeview",
            height=7,
        )
        self._genealogy.heading("#0", text="Chair / component", anchor="w")
        self._genealogy.column("#0", width=250, anchor="w")
        for col, title, width in (
            ("variant", "Variant", 250),
            ("machine", "Station", 200),
            ("timestamp", "Timestamp", 240),
        ):
            self._genealogy.heading(col, text=title, anchor="w")
            self._genealogy.column(col, width=width, anchor="w")
        genealogy_scrollbar = ttk.Scrollbar(
            genealogy_tab, orient="vertical", command=self._genealogy.yview,
            style="Chair.Vertical.TScrollbar",
        )
        self._genealogy.configure(yscrollcommand=genealogy_scrollbar.set)
        self._genealogy.pack(side="left", fill="both", expand=True, padx=(12, 0), pady=12)
        genealogy_scrollbar.pack(side="right", fill="y", padx=(0, 12), pady=12)

    # ── State helpers ────────────────────────────────────────────────────────
    def _set_status(self, text: str, kind: str) -> None:
        self._status_var.set(text.upper())
        self._status_dot.configure(fg=STATUS_COLORS.get(kind, MUTED))

    def _add_log_row(
        self,
        item: str,
        station: str,
        reason: str,
        *,
        order_number: int | str = "—",
        timestamp: datetime | None = None,
        fault: bool = False,
    ) -> None:
        count = len(self._log.get_children())
        tags = ["even" if count % 2 else "odd"]
        if fault:
            tags.append("fault")
        happened = timestamp or datetime.now().astimezone()
        self._log.insert(
            "", "end",
            values=(
                f"#{order_number}" if order_number != "—" else "—",
                happened.astimezone().strftime("%Y-%m-%d %H:%M:%S"),
                item,
                station,
                reason,
            ),
            tags=tags,
        )
        self._log.yview_moveto(1.0)
        self._log_count_var.set(f"{count + 1} event{'s' if count else ''}")

    def _insert_genealogy(self, chair) -> None:
        timestamp = chair.timestamp.astimezone().strftime("%Y-%m-%d %H:%M:%S")
        parent = self._genealogy.insert(
            "",
            "end",
            text=f"Chair #{chair.serial} · Order #{chair.order_number} {chair.order_name}",
            values=("", "Assembly", timestamp),
            open=True,
        )
        for name, component in chair.components.items():
            component_time = component.timestamp.astimezone().strftime("%Y-%m-%d %H:%M:%S")
            self._genealogy.insert(
                parent,
                "end",
                text=f"{name.title()} #{component.serial}",
                values=(component.variant, component.machine, component_time),
            )

    def _allocate_order_numbers(self, orders: list[WorkOrder]) -> list[WorkOrder]:
        numbered = []
        for order in orders:
            numbered.append(
                WorkOrder(
                    self._next_order_number,
                    order.name,
                    order.quantity,
                    dict(order.parts),
                )
            )
            self._next_order_number += 1
        return numbered

    def _update_queue_summary(self) -> None:
        current = self._current_order
        next_order = self._pending_orders[0] if self._pending_orders else None
        if current:
            data = self._mes.data(current.order_number)
            text = (
                f"Current: #{current.order_number} {current.name}  ·  "
                f"Shipped {data.produced}/{data.target}  ·  "
                f"Rejected {data.rejected}  ·  Yield {data.yield_pct():.1f}%"
            )
            if next_order:
                text += f"  ·  Next: #{next_order.order_number} {next_order.name}"
            else:
                text += "  ·  No more queued orders"
        elif next_order:
            text = (
                f"{len(self._pending_orders)} order(s) waiting  ·  "
                f"Next: #{next_order.order_number} {next_order.name}"
            )
        else:
            text = "Queue complete  ·  Configure new work orders to produce more chairs"
        self._queue_summary_var.set(text)

    def _configure_orders(self) -> None:
        if self._running:
            messagebox.showwarning(
                "Production running",
                "Stop production before changing the work-order queue.",
                parent=self,
            )
            return
        WorkOrderDialog(self, list(self._configured_orders), self._apply_work_orders)

    def _apply_work_orders(self, orders: list[WorkOrder]) -> None:
        self._configured_orders = self._allocate_order_numbers(orders)
        self._pending_orders = list(self._configured_orders)
        self._faulted = False
        self._start_button.set_enabled(bool(self._pending_orders))
        self._orders_button.set_enabled(True)
        self._set_status("Idle", "idle")
        self._step_var.set("Work orders ready")
        self._update_queue_summary()

    def _download_report(self) -> None:
        filename = filedialog.asksaveasfilename(
            parent=self,
            title="Save chair production report",
            defaultextension=".pdf",
            initialfile=f"chair_production_report_{datetime.now():%Y%m%d_%H%M%S}.pdf",
            filetypes=(("PDF document", "*.pdf"),),
        )
        if not filename:
            return
        try:
            write_production_report(
                filename,
                self._mes.report_snapshot(),
                self._elapsed(),
            )
        except Exception as exc:
            logger.exception("Could not write chair production report")
            messagebox.showerror("Report export failed", str(exc), parent=self)
            return
        messagebox.showinfo(
            "Report saved",
            f"Production report saved to:\n{filename}",
            parent=self,
        )

    def _elapsed(self) -> float:
        extra = time.monotonic() - self._run_started if self._run_started else 0.0
        return self._run_seconds + extra

    def _tick(self) -> None:
        if self._closed:
            return
        elapsed = self._elapsed()
        h, rem = divmod(int(elapsed), 3600)
        m, s = divmod(rem, 60)
        self._runtime_var.set(f"Run time {h:02d}:{m:02d}:{s:02d}")
        rate = self._produced / (elapsed / 60) if elapsed >= 1 else 0.0
        self._rate_var.set(f"{rate:.1f}")
        self.after(500, self._tick)

    @staticmethod
    def _station_stage(station: str) -> str | None:
        lowered = station.lower()
        if lowered.startswith("qc "):
            return f"qc_{lowered[3:]}"
        if lowered.startswith("final"):
            return "final_qc"
        return None

    # ── Controls ─────────────────────────────────────────────────────────────
    def _start(self) -> None:
        if self._running or self._faulted:
            return
        if not self._pending_orders:
            messagebox.showinfo(
                "No work orders",
                "Configure at least one chair work order before starting.",
                parent=self,
            )
            return
        orders = list(self._pending_orders)
        try:
            self._mes.configure(orders)
        except ValueError as exc:
            messagebox.showerror("Work-order error", str(exc), parent=self)
            return
        self._running = True
        self._stop_event.clear()
        random.seed()
        self._run_started = time.monotonic()
        self._set_status("Running", "running")
        self._step_var.set("Starting line")
        self._start_button.set_enabled(False)
        self._stop_button.set_enabled(True)
        self._reset_button.set_enabled(False)
        self._orders_button.set_enabled(False)
        self._worker = threading.Thread(
            target=self._run_queue, args=(orders,), daemon=True
        )
        self._worker.start()
        self._push_telemetry()

    def _run_queue(self, orders: list[WorkOrder]) -> None:
        current_order: WorkOrder | None = None
        try:
            for order in orders:
                if self._stop_event.is_set():
                    break
                current_order = order
                self._events.put({"type": EVENT_ORDER_STARTED, "order": order})
                line_data = self._mes.data(order.order_number)
                remaining = max(0, order.quantity - line_data.produced)
                if not remaining:
                    self._mes.set_status(order.order_number, LineStatus.DONE)
                    self._events.put(
                        {
                            "type": EVENT_ORDER_FINISHED,
                            "order": order,
                            "status": LineStatus.DONE,
                        }
                    )
                    continue
                self._mes.set_status(order.order_number, LineStatus.RUNNING)

                def stage_event(stage: str, component: str) -> None:
                    self._events.put(
                        {
                            "type": EVENT_STAGE,
                            "order_number": order.order_number,
                            "stage": stage,
                            "component": component,
                        }
                    )

                def reject_event(rejection: Rejection) -> None:
                    self._mes.record_rejected(order.order_number, rejection)
                    self._events.put(
                        {
                            "type": EVENT_REJECT,
                            "order_number": order.order_number,
                            "rejection": rejection,
                        }
                    )

                line = ProductionLine(
                    stage_callback=stage_event,
                    reject_callback=reject_event,
                    stop_event=self._stop_event,
                    stage_delay=STAGE_DELAY,
                    component_variants=order.parts,
                    defect_multipliers=order.multipliers(),
                    order_number=order.order_number,
                    order_name=order.name,
                )
                produced_this_run = 0
                while produced_this_run < remaining and not self._stop_event.is_set():
                    chair = line.produce_one()
                    if chair is not None:
                        self._mes.record_produced(order.order_number, chair)
                        produced_this_run += 1
                        self._events.put(
                            {
                                "type": EVENT_PRODUCT,
                                "order_number": order.order_number,
                                "chair": chair,
                            }
                        )

                status = (
                    LineStatus.DONE
                    if self._mes.data(order.order_number).target_met()
                    else LineStatus.STOPPED
                )
                self._mes.set_status(order.order_number, status)
                self._events.put(
                    {
                        "type": EVENT_ORDER_FINISHED,
                        "order": order,
                        "status": status,
                    }
                )
                if self._stop_event.is_set():
                    break
        except Exception as exc:
            logger.exception("Chair MES production queue stopped unexpectedly")
            if current_order is not None:
                self._mes.set_status(current_order.order_number, LineStatus.STOPPED)
                self._events.put(
                    {
                        "type": EVENT_ORDER_FINISHED,
                        "order": current_order,
                        "status": LineStatus.STOPPED,
                    }
                )
            self._events.put({"type": EVENT_ERROR, "message": str(exc)})
        finally:
            self._events.put({"type": EVENT_STOPPED})

    def _stop(self) -> None:
        if self._running:
            self._stop_event.set()
            self._set_status("Stopping…", "stopping")
            self._stop_button.set_enabled(False)

    def _reset(self) -> None:
        if self._running:
            return
        self._faulted = False
        self._produced, self._rejects = self._mes.totals()
        self._produced_var.set(str(self._produced))
        self._rejects_var.set(str(self._rejects))
        self._update_quality()
        self._set_status("Idle", "idle")
        self._step_var.set("MES history retained")
        self._start_button.set_enabled(bool(self._pending_orders))
        self._orders_button.set_enabled(True)
        self._set_active_stage(None)
        self._push_telemetry()

    # ── Event loop ───────────────────────────────────────────────────────────
    def _poll_events(self) -> None:
        try:
            while True:
                event = self._events.get_nowait()
                event_type = event["type"]
                if event_type == EVENT_ORDER_STARTED:
                    order: WorkOrder = event["order"]
                    self._current_order = order
                    self._pending_orders = [
                        queued
                        for queued in self._pending_orders
                        if queued.order_number != order.order_number
                    ]
                    self._step_var.set(f"Starting Order #{order.order_number}: {order.name}")
                    self._update_queue_summary()
                if event_type == EVENT_STAGE:
                    if (
                        self._current_order is None
                        or event.get("order_number") != self._current_order.order_number
                    ):
                        continue
                    stage = event["stage"]
                    self._step_var.set(STAGES.get(stage, stage.replace("_", " ").title()))
                    self._set_active_stage(stage)
                elif event_type == EVENT_REJECT:
                    rejection: Rejection = event["rejection"]
                    self._produced, self._rejects = self._mes.totals()
                    self._rejects_var.set(str(self._rejects))
                    self._produced_var.set(str(self._produced))
                    self._add_log_row(
                        rejection.item,
                        rejection.station,
                        rejection.reason,
                        order_number=rejection.order_number,
                        timestamp=rejection.timestamp,
                    )
                    stage = self._station_stage(rejection.station)
                    if stage:
                        self._flash_stage(stage)
                    self._update_quality()
                    self._update_queue_summary()
                    self._push_telemetry()
                elif event_type == EVENT_PRODUCT:
                    self._produced, self._rejects = self._mes.totals()
                    self._produced_var.set(str(self._produced))
                    self._rejects_var.set(str(self._rejects))
                    self._insert_genealogy(event["chair"])
                    self._update_quality()
                    self._update_queue_summary()
                    self._push_telemetry()
                elif event_type == EVENT_ORDER_FINISHED:
                    order = event["order"]
                    status: LineStatus = event["status"]
                    if (
                        status is LineStatus.STOPPED
                        and self._mes.data(order.order_number).produced < order.quantity
                        and all(
                            queued.order_number != order.order_number
                            for queued in self._pending_orders
                        )
                    ):
                        self._pending_orders.insert(0, order)
                    if (
                        self._current_order is not None
                        and self._current_order.order_number == order.order_number
                    ):
                        self._current_order = None
                    self._update_queue_summary()
                elif event_type == EVENT_STATUS:
                    self._set_status(event["message"], "running")
                elif event_type == EVENT_ERROR:
                    self._faulted = True
                    self._set_status("Fault", "fault")
                    self._step_var.set(event["message"])
                    self._add_log_row("Machine", "Production line", event["message"], fault=True)
                elif event_type == EVENT_STOPPED:
                    self._running = False
                    if self._run_started is not None:
                        self._run_seconds += time.monotonic() - self._run_started
                        self._run_started = None
                    if not self._closed:
                        if self._faulted:
                            self._set_status("Fault — reset required", "fault")
                        elif not self._pending_orders and self._current_order is None:
                            self._set_status("Queue complete", "stopped")
                            self._step_var.set("All work orders completed")
                        else:
                            self._set_status("Stopped", "stopped")
                            self._step_var.set("Line stopped")
                        self._set_active_stage(None)
                        self._start_button.set_enabled(
                            bool(self._pending_orders) and not self._faulted
                        )
                        self._stop_button.set_enabled(False)
                        self._reset_button.set_enabled(True)
                        self._orders_button.set_enabled(True)
                        self._update_queue_summary()
                        self._push_telemetry()
        except queue.Empty:
            pass
        if not self._closed:
            self.after(50, self._poll_events)

    def _update_quality(self) -> None:
        total = self._produced + self._rejects
        yield_rate = self._produced / total * 100 if total else 0.0
        self._yield_var.set(f"{yield_rate:.1f}%")

    def _push_telemetry(self) -> None:
        total = self._produced + self._rejects
        self._influx.push(
            {
                "chairs_produced": self._produced,
                "rejects": self._rejects,
                "defect_rate": (self._rejects / total) if total else 0.0,
                "state": "running" if self._running else "idle",
            }
        )

    def _close(self) -> None:
        self._closed = True
        self._stop_event.set()
        self._influx.stop()
        self.destroy()


if __name__ == "__main__":
    app = ChairLineHMI()
    app.mainloop()
