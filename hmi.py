"""Tkinter operator HMI for the chair production line."""

from __future__ import annotations

import logging
import queue
import random
import threading
import tkinter as tk
from tkinter import ttk

from prod import ProductionLine, Rejection
from telemetry import InfluxDBWriter

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(name)s: %(message)s",
)
logger = logging.getLogger(__name__)

BG = "#111827"
PANEL = "#1f2937"
HEADER = "#0b1220"
ACCENT = "#38bdf8"
GREEN = "#34d399"
RED = "#fb7185"
AMBER = "#fbbf24"
FG = "#e5e7eb"
MUTED = "#94a3b8"

COMPONENTS = ("seat", "backrest", "legs", "fasteners")
COMPONENT_COLORS = {
    "seat": "#60a5fa",
    "backrest": "#c084fc",
    "legs": "#34d399",
    "fasteners": "#fb923c",
    "chair": "#fbbf24",
}
STAGES = {
    "make_seat": "SEAT\nFABRICATION",
    "qc_seat": "SEAT\nQC",
    "make_backrest": "BACKREST\nFABRICATION",
    "qc_backrest": "BACKREST\nQC",
    "make_legs": "LEG\nFABRICATION",
    "qc_legs": "LEG\nQC",
    "make_fasteners": "FASTENER\nPREP",
    "qc_fasteners": "FASTENER\nQC",
    "assembly": "ASSEMBLY",
    "final_qc": "FINAL\nINSPECTION",
    "packaging": "PACKAGING",
    "shipped": "READY TO\nSHIP",
}
EVENT_STAGE = "stage"
EVENT_REJECT = "reject"
EVENT_PRODUCT = "product"
EVENT_STATUS = "status"
EVENT_STOPPED = "stopped"
EVENT_ERROR = "error"
STAGE_DELAY = 0.35


class ChairLineHMI(tk.Tk):
    def __init__(self) -> None:
        super().__init__()
        self.title("Chair Production Line | Operator HMI")
        self.configure(bg=BG)
        self.minsize(1000, 700)
        self._events: queue.Queue[dict] = queue.Queue()
        self._stop_event = threading.Event()
        self._worker: threading.Thread | None = None
        self._running = False
        self._faulted = False
        self._closed = False
        self._produced = 0
        self._rejects = 0
        self._active_stage: str | None = None
        self._stage_shapes: dict[str, tuple[int, int]] = {}
        self._influx = InfluxDBWriter()
        self._influx.start()

        self._build_ui()
        self.protocol("WM_DELETE_WINDOW", self._close)
        self.after(50, self._poll_events)

    def _build_ui(self) -> None:
        header = tk.Frame(self, bg=HEADER, padx=22, pady=14)
        header.pack(fill="x")
        tk.Label(
            header,
            text="CHAIR PRODUCTION LINE",
            bg=HEADER,
            fg=ACCENT,
            font=("Segoe UI", 19, "bold"),
        ).pack(side="left")
        self._status_var = tk.StringVar(value="IDLE  |  Ready to start")
        tk.Label(
            header,
            textvariable=self._status_var,
            bg=HEADER,
            fg=AMBER,
            font=("Segoe UI", 11, "bold"),
        ).pack(side="right")

        controls = tk.Frame(self, bg=BG, padx=22, pady=16)
        controls.pack(fill="x")
        self._produced_var = tk.StringVar(value="0")
        self._rejects_var = tk.StringVar(value="0")
        self._counter_tile(controls, "GOOD CHAIRS", self._produced_var, GREEN)
        self._counter_tile(controls, "REJECTED ITEMS", self._rejects_var, RED)

        buttons = tk.Frame(controls, bg=BG)
        buttons.pack(side="right", padx=(18, 0))
        self._start_button = self._button(
            buttons, "START", GREEN, self._start, fg="#052e16"
        )
        self._stop_button = self._button(
            buttons, "STOP", RED, self._stop, fg="#450a0a", state="disabled"
        )
        self._reset_button = self._button(
            buttons, "RESET", ACCENT, self._reset, fg="#082f49"
        )

        tk.Label(
            self,
            text="PROCESS FLOW  |  Four inspected components are assembled into each chair",
            bg=BG,
            fg=MUTED,
            font=("Segoe UI", 10, "bold"),
        ).pack(anchor="w", padx=24, pady=(4, 8))
        self._build_pipeline()

        quality = tk.Frame(self, bg=BG, padx=22, pady=10)
        quality.pack(fill="x")
        self._quality_var = tk.StringVar(value="First-pass yield: —")
        tk.Label(
            quality,
            textvariable=self._quality_var,
            bg=BG,
            fg=FG,
            font=("Segoe UI", 11),
        ).pack(side="left")
        tk.Label(
            quality,
            text="Parts: seat • backrest • four legs • fasteners",
            bg=BG,
            fg=MUTED,
            font=("Segoe UI", 10),
        ).pack(side="right")

        log_frame = tk.Frame(self, bg=BG, padx=22, pady=8)
        log_frame.pack(fill="both", expand=True)
        tk.Label(
            log_frame,
            text="QUALITY / MACHINE EVENT LOG",
            bg=BG,
            fg=MUTED,
            font=("Segoe UI", 10, "bold"),
        ).pack(anchor="w", pady=(0, 6))
        style = ttk.Style(self)
        style.theme_use("clam")
        style.configure(
            "Chair.Treeview",
            background=PANEL,
            foreground=FG,
            fieldbackground=PANEL,
            rowheight=27,
            font=("Segoe UI", 10),
        )
        style.configure(
            "Chair.Treeview.Heading",
            background=HEADER,
            foreground=ACCENT,
            font=("Segoe UI", 10, "bold"),
        )
        self._log = ttk.Treeview(
            log_frame,
            columns=("item", "station", "reason"),
            show="headings",
            style="Chair.Treeview",
            height=9,
        )
        for col, width in (("item", 180), ("station", 200), ("reason", 520)):
            self._log.heading(col, text=col.title())
            self._log.column(col, width=width, anchor="w")
        scrollbar = ttk.Scrollbar(log_frame, orient="vertical", command=self._log.yview)
        self._log.configure(yscrollcommand=scrollbar.set)
        self._log.pack(side="left", fill="both", expand=True)
        scrollbar.pack(side="right", fill="y")
        self._log.tag_configure("reject", foreground=RED)

    def _counter_tile(
        self, parent: tk.Frame, label: str, value: tk.StringVar, color: str
    ) -> None:
        tile = tk.Frame(parent, bg=PANEL, padx=22, pady=9)
        tile.pack(side="left", padx=(0, 10))
        tk.Label(tile, text=label, bg=PANEL, fg=MUTED, font=("Segoe UI", 9)).pack()
        tk.Label(
            tile, textvariable=value, bg=PANEL, fg=color, font=("Segoe UI", 27, "bold")
        ).pack()

    def _button(
        self,
        parent: tk.Frame,
        text: str,
        color: str,
        command,
        *,
        fg: str,
        state: str = "normal",
    ) -> tk.Button:
        button = tk.Button(
            parent,
            text=text,
            command=command,
            state=state,
            bg=color,
            fg=fg,
            activebackground=color,
            relief="flat",
            width=9,
            padx=8,
            pady=9,
            font=("Segoe UI", 10, "bold"),
            cursor="hand2",
        )
        button.pack(side="left", padx=4)
        return button

    def _build_pipeline(self) -> None:
        canvas = tk.Canvas(
            self, width=950, height=245, bg=PANEL, highlightthickness=0
        )
        self._pipeline_canvas = canvas
        canvas.pack(fill="x", padx=22, pady=4)
        lane_y = {"seat": 38, "backrest": 82, "legs": 126, "fasteners": 170}
        x_make, x_qc, x_assembly, x_final, x_pack = 75, 235, 475, 665, 840

        for name in COMPONENTS:
            y = lane_y[name]
            canvas.create_line(x_make + 50, y, x_qc - 50, y, fill="#64748b", arrow=tk.LAST)
            canvas.create_line(x_qc + 50, y, x_assembly - 65, 106, fill="#64748b", arrow=tk.LAST)
            self._draw_stage(canvas, x_make, y, f"MAKE\n{name.upper()}", f"make_{name}")
            self._draw_stage(canvas, x_qc, y, f"QC\n{name.upper()}", f"qc_{name}")

        self._draw_stage(canvas, x_assembly, 106, "FRAME\nASSEMBLY", "assembly")
        self._draw_stage(canvas, x_final, 106, "FINAL\nINSPECTION", "final_qc")
        self._draw_stage(canvas, x_pack, 106, "PACK &\nSHIP", "packaging")
        canvas.create_line(x_assembly + 52, 106, x_final - 52, 106, fill="#64748b", arrow=tk.LAST)
        canvas.create_line(x_final + 52, 106, x_pack - 52, 106, fill="#64748b", arrow=tk.LAST)
        tk.Label(
            self,
            text="Fabricate & inspect parts  →  Join chair frame  →  Final QC  →  Pack",
            bg=BG,
            fg=MUTED,
            font=("Segoe UI", 9),
        ).pack(anchor="w", padx=26, pady=(2, 0))

    def _draw_stage(self, canvas: tk.Canvas, x: int, y: int, label: str, key: str) -> None:
        rect = canvas.create_rectangle(
            x - 52, y - 16, x + 52, y + 16,
            fill=BG, outline="#64748b", width=1,
        )
        text = canvas.create_text(
            x, y, text=label, fill=MUTED, font=("Segoe UI", 7, "bold"), justify="center"
        )
        self._stage_shapes[key] = (rect, text)

    def _highlight(self, stage: str, component: str) -> None:
        if self._active_stage in self._stage_shapes:
            old_rect, old_text = self._stage_shapes[self._active_stage]
            self._pipeline_canvas.itemconfigure(old_rect, fill=BG, outline="#64748b")
            self._pipeline_canvas.itemconfigure(old_text, fill=MUTED)
        self._active_stage = stage
        if stage in self._stage_shapes:
            rect, text = self._stage_shapes[stage]
            color = COMPONENT_COLORS.get(component, ACCENT)
            self._pipeline_canvas.itemconfigure(rect, fill=color, outline=color)
            self._pipeline_canvas.itemconfigure(text, fill="#111827")

    def _start(self) -> None:
        if self._running or self._faulted:
            return
        self._running = True
        self._stop_event.clear()
        random.seed()
        self._status_var.set("RUNNING  |  Production line active")
        self._start_button.configure(state="disabled")
        self._stop_button.configure(state="normal")
        self._reset_button.configure(state="disabled")
        self._worker = threading.Thread(target=self._run_line, daemon=True)
        self._worker.start()
        self._push_telemetry()

    def _run_line(self) -> None:
        def stage_event(stage: str, component: str) -> None:
            self._events.put({"type": EVENT_STAGE, "stage": stage, "component": component})

        def reject_event(rejection: Rejection) -> None:
            self._events.put({"type": EVENT_REJECT, "rejection": rejection})

        line = ProductionLine(
            stage_callback=stage_event,
            reject_callback=reject_event,
            stop_event=self._stop_event,
            stage_delay=STAGE_DELAY,
        )
        self._events.put({"type": EVENT_STATUS, "message": "RUNNING  |  Production line active"})
        try:
            while not self._stop_event.is_set():
                chair = line.produce_one()
                if chair is not None:
                    self._events.put({"type": EVENT_PRODUCT})
        except Exception as exc:
            logger.exception("Production line stopped because of an unexpected error")
            self._events.put({"type": EVENT_ERROR, "message": str(exc)})
        finally:
            self._events.put({"type": EVENT_STOPPED})

    def _stop(self) -> None:
        if self._running:
            self._stop_event.set()
            self._status_var.set("STOPPING  |  Finishing current operation")
            self._stop_button.configure(state="disabled")

    def _reset(self) -> None:
        if self._running:
            return
        self._faulted = False
        self._produced = 0
        self._rejects = 0
        self._produced_var.set("0")
        self._rejects_var.set("0")
        self._quality_var.set("First-pass yield: —")
        self._log.delete(*self._log.get_children())
        self._status_var.set("IDLE  |  Counters reset")
        self._reset_pipeline()
        self._push_telemetry()

    def _reset_pipeline(self) -> None:
        for rect, text in self._stage_shapes.values():
            self._pipeline_canvas.itemconfigure(rect, fill=BG, outline="#64748b")
            self._pipeline_canvas.itemconfigure(text, fill=MUTED)
        self._active_stage = None

    def _poll_events(self) -> None:
        try:
            while True:
                event = self._events.get_nowait()
                event_type = event["type"]
                if event_type == EVENT_STAGE:
                    self._highlight(event["stage"], event["component"])
                    label = STAGES.get(event["stage"], event["stage"].upper())
                    self._status_var.set(f"RUNNING  |  {label.replace(chr(10), ' ')}")
                elif event_type == EVENT_REJECT:
                    rejection: Rejection = event["rejection"]
                    self._rejects += 1
                    self._rejects_var.set(str(self._rejects))
                    self._log.insert(
                        "",
                        "end",
                        values=(rejection.item, rejection.station, rejection.reason),
                        tags=("reject",),
                    )
                    self._log.yview_moveto(1.0)
                    self._update_quality()
                    self._push_telemetry()
                elif event_type == EVENT_PRODUCT:
                    self._produced += 1
                    self._produced_var.set(str(self._produced))
                    self._update_quality()
                    self._push_telemetry()
                elif event_type == EVENT_STATUS:
                    self._status_var.set(event["message"])
                elif event_type == EVENT_ERROR:
                    self._faulted = True
                    self._status_var.set(f"FAULT  |  {event['message']}")
                    self._log.insert(
                        "", "end", values=("Machine", "Production line", event["message"]),
                        tags=("reject",),
                    )
                elif event_type == EVENT_STOPPED:
                    self._running = False
                    if not self._closed:
                        if self._faulted:
                            self._status_var.set("FAULT  |  Reset required before restart")
                        else:
                            self._status_var.set("IDLE  |  Production line stopped")
                        self._start_button.configure(
                            state="disabled" if self._faulted else "normal"
                        )
                        self._stop_button.configure(state="disabled")
                        self._reset_button.configure(state="normal")
                        self._reset_pipeline()
                        self._push_telemetry()
        except queue.Empty:
            pass
        if not self._closed:
            self.after(50, self._poll_events)

    def _update_quality(self) -> None:
        total = self._produced + self._rejects
        yield_rate = self._produced / total * 100 if total else 0.0
        self._quality_var.set(f"First-pass yield: {yield_rate:.1f}%")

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
