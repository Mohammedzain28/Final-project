# Chair Production Line

A Python simulation of a chair manufacturing line, following the same file structure as the Ball Pen Production Line example.

The line fabricates and inspects four components—seat, backrest, legs, and fasteners—then assembles, inspects, and packages each chair. Defective parts and chairs are rejected with the station and reason shown in the HMI.

## Run

Requires Python 3.10+ and a desktop session for Tkinter.

```powershell
python hmi.py
```

The HMI has **START**, **STOP**, and **RESET** controls, production counters, a process view, and a defect log. Run `python prod.py` to see the backend simulation in the terminal. Run `python anim.py` to regenerate `chair_production_line.gif`.

For InfluxDB telemetry, install the optional client with `python -m pip install influxdb-client` and run an InfluxDB 2.x instance. The HMI writes to `http://localhost:8086`, organization `chair-factory`, bucket `factory`, using the token `chair-demo-token` by default. Override these with `INFLUX_URL`, `INFLUX_ORG`, `INFLUX_BUCKET`, and `INFLUX_TOKEN`. If the client is not installed, the production simulation still works without telemetry.

To create a Grafana dashboard, connect Grafana to the same InfluxDB instance and query measurement `chair_line`. The HMI records `chairs_produced`, `rejects`, `defect_rate`, and `state`.

## Files

- `prod.py` — chair components, stations, quality control, and production logic.
- `hmi.py` — operator interface and optional InfluxDB writer.
- `anim.py` — production-line animation generator.
- `chair_production_line.gif` — generated animation.
- `README.md` — setup and project notes.

AI was used to help create and adapt this project. Review the code and include the AI-use disclosure, relevant prompts, corrections, and benefits in the assignment appendix.
