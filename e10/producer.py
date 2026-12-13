"""Publish simulated chair-line sensor readings to InfluxDB."""

from __future__ import annotations

import logging
import os
import random
import signal
import time

from influxdb_client import InfluxDBClient, Point
from influxdb_client.client.write_api import SYNCHRONOUS

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(message)s",
)
logger = logging.getLogger("chair-e10")

SETPOINT_C = 80.0
MIN_PRESS_TEMPERATURE_C = 74.0
HEATER_GAIN_C_PER_SECOND = 0.25
PRESS_COOLING_C_PER_SECOND = 0.10
STATE_CODES = {"idle": 0, "productive": 1, "downtime": 2, "fault": 3}


class PressController:
    def __init__(self) -> None:
        self._integral = 0.0
        self._previous_error = 0.0

    def output(self, measured: float, setpoint: float, elapsed: float) -> float:
        error = setpoint - measured
        derivative = (error - self._previous_error) / elapsed
        candidate_integral = self._integral + error * elapsed
        raw_output = 12.0 * error + 0.8 * candidate_integral + 0.4 * derivative

        if 0.0 < raw_output < 100.0 or (
            raw_output >= 100.0 and error < 0.0
        ) or (raw_output <= 0.0 and error > 0.0):
            self._integral = candidate_integral

        self._previous_error = error
        return max(0.0, min(100.0, raw_output))


def main() -> None:
    url = os.getenv("INFLUX_URL", "http://localhost:8086")
    token = os.getenv("INFLUX_TOKEN", "table-demo-token")
    org = os.getenv("INFLUX_ORG", "chair-factory")
    bucket = os.getenv("INFLUX_BUCKET", "factory")
    interval = float(os.getenv("SAMPLE_INTERVAL", "2"))
    if interval <= 0:
        raise ValueError("SAMPLE_INTERVAL must be greater than zero")

    client = InfluxDBClient(url=url, token=token, org=org, timeout=5000)
    write_api = client.write_api(write_options=SYNCHRONOUS)
    running = True

    def stop(_signal_number: int, _frame: object) -> None:
        nonlocal running
        running = False

    signal.signal(signal.SIGTERM, stop)
    signal.signal(signal.SIGINT, stop)

    controller = PressController()
    press_temperature = 76.0
    total_energy_kwh = 0.0
    machine_state = "idle"
    next_state_change = time.monotonic()
    heater_fault_until = 0.0
    logger.info("Publishing E10 chair-line telemetry to %s", url)

    try:
        while running:
            started = time.monotonic()
            elapsed = max(interval, 0.1)

            if started >= next_state_change:
                machine_state = random.choices(
                    ("productive", "idle", "downtime"),
                    weights=(0.72, 0.20, 0.08),
                )[0]
                next_state_change = started + random.uniform(25.0, 55.0)

            if started >= heater_fault_until and random.random() < 0.002:
                heater_fault_until = started + random.uniform(35.0, 55.0)
                logger.warning("Simulated hot-press heater fault")

            requested_output = controller.output(
                press_temperature, SETPOINT_C, elapsed
            )
            heater_fault = started < heater_fault_until
            heater_output = 0.0 if heater_fault else requested_output
            press_temperature += (
                heater_output / 100.0 * HEATER_GAIN_C_PER_SECOND
                - PRESS_COOLING_C_PER_SECOND
            ) * elapsed
            press_temperature += random.gauss(0.0, 0.025)
            press_temperature = max(20.0, press_temperature)
            press_fault = heater_fault or (
                machine_state == "productive"
                and press_temperature < MIN_PRESS_TEMPERATURE_C
            )
            state = "fault" if press_fault else machine_state

            vibration = max(
                0.1,
                random.gauss(
                    {"productive": 0.9, "idle": 0.45, "downtime": 1.8, "fault": 2.5}[
                        state
                    ],
                    0.12,
                ),
            )
            power_kw = (
                0.7
                + (1.7 if state == "productive" else 0.25)
                + heater_output * 0.018
            )
            total_energy_kwh += power_kw * elapsed / 3600.0

            point = (
                Point("chair_line")
                .tag("line", "E10")
                .tag("source", "sensor")
                .field("press_temperature", round(press_temperature, 2))
                .field("temperature_setpoint", SETPOINT_C)
                .field("heater_output", round(heater_output, 2))
                .field("press_fault", int(press_fault))
                .field("machine_state", state)
                .field("state_code", STATE_CODES[state])
                .field("motor_vibration_mm_s", round(vibration, 3))
                .field("power_kw", round(power_kw, 3))
                .field("energy_kwh", round(total_energy_kwh, 5))
            )
            try:
                write_api.write(bucket=bucket, org=org, record=point)
            except Exception:
                logger.exception("Could not write E10 chair sensor data to InfluxDB")

            if not press_fault and state == "productive":
                logger.info(
                    "state=%s press=%.1f C heater=%.0f%% vibration=%.2f mm/s",
                    state,
                    press_temperature,
                    heater_output,
                    vibration,
                )
            time.sleep(max(0.0, interval - (time.monotonic() - started)))
    finally:
        write_api.close()
        client.close()


if __name__ == "__main__":
    main()
