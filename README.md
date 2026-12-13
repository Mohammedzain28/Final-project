# Chair Production Line

A Python simulation and operator HMI for a small chair-manufacturing line. The implementation uses the ball-pen production-line example as a reference for its station-based flow, quality gates, operator controls, and telemetry integration; the chair-specific components, defect criteria, assembly, and dashboard are implemented here.

## Production process

Each chair is built from four tracked component groups:

1. Seat
2. Backrest
3. Legs (the set of four legs)
4. Fasteners

Each component is fabricated and inspected before entering its buffer. The assembly station combines one good part from each buffer. Final inspection rejects incomplete chairs and chairs with loose or misaligned joints; good chairs are packaged and counted as shipped. The default simulation defect rates are 5% per component group and 2% at assembly. Every rejection is recorded with its part, station, and reason.

## Run the application

Requirements: Python 3.10+ and a desktop session for Tkinter.

```powershell
python -m pip install -r requirements.txt
python hmi.py
```

In the HMI, use **START**, **STOP**, and **RESET** to operate the simulated line. The production diagram highlights each active step. The event table identifies the station and reason for every detected defect.

Run the backend without the HMI:

```powershell
python prod.py
```

Generate a standalone animated line diagram:

```powershell
python anim.py
```

This saves `chair_production_line.gif` in the project directory.

Run the focused backend tests:

```powershell
python -m unittest -v
```

## InfluxDB and Grafana

Start the local telemetry stack with Docker Compose:

```powershell
docker compose up -d
```

Then run the HMI on the host. It writes chair count, rejects, reject rate, and machine state to InfluxDB. Grafana is available at [http://localhost:3000](http://localhost:3000) (`admin` / `chair-demo-password`) with the **Chair Production Line** dashboard provisioned automatically. InfluxDB is available at [http://localhost:8086](http://localhost:8086).

The default credentials and token are for local coursework demonstration only. Set `INFLUX_TOKEN` before `docker compose up` and set `INFLUX_TOKEN`, `INFLUX_URL`, `INFLUX_ORG`, and `INFLUX_BUCKET` to matching values when changing the local stack configuration. Do not expose this demo stack publicly with its sample credentials.

Telemetry is optional for operating the simulator: if the InfluxDB Python client is missing, the HMI logs a warning and continues without database writes. Install `requirements.txt` to enable telemetry and animation support.

## Project structure

- `prod.py` — component, quality, station, assembly, and line simulation logic.
- `hmi.py` — Tkinter start/stop/reset HMI, pipeline view, counters, and rejection log.
- `telemetry.py` — asynchronous InfluxDB writer.
- `anim.py` — optional Matplotlib animation generator.
- `docker-compose.yml` and Grafana provisioning files — local time-series database and dashboard.
- `test_prod.py` — focused tests for assembly, quality rejection, and input validation.

## Academic-use note

This code was generated with AI assistance and adapted for a chair product. The assignment requires students who use AI to disclose it, include relevant prompts and outputs in their appendix, explain any corrections they made, and discuss the benefits of the tool. Review, run, and understand the implementation, then complete those course-specific materials and the written project report in your own words.
