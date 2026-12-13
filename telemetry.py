"""Optional asynchronous InfluxDB telemetry for the chair production line."""

from __future__ import annotations

import logging
import os
import queue
import threading
from datetime import datetime, timezone

logger = logging.getLogger(__name__)


class InfluxDBWriter(threading.Thread):
    """Write HMI snapshots off the UI thread; the simulator works without DB."""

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
                "InfluxDB telemetry disabled: install requirements.txt to enable it"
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
