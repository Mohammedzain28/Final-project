# Chair Manufacturing Execution System

A Python production-line simulation and MES for manufacturing chairs. It follows the Ball Pen MES reference structure while using chair-specific components, recipes, defects, and traceability.

Each chair is assembled from a seat, backrest, legs, and fasteners. The line fabricates and inspects each component, assembles the chair, performs final inspection, and packages accepted chairs. Defective components and assemblies are recorded with their station and reason.

## Run

Requires Python 3.10+ and a desktop session for Tkinter:

```powershell
python mes_hmi.py
```

The HMI supports configurable work-order queues (up to six orders), per-order chair quantities, component variant selection, saved recipes, live production/yield counts, a rejection history, and chair/component genealogy. Completed work orders advance automatically. The **PDF REPORT** button saves a report of all production, rejects, work orders, and traceability recorded during the current application session. The report uses the Python standard library.

Run the backend in a terminal with `python prod.py`. Regenerate the line animation with `python anim.py` (install `matplotlib` and `Pillow` first).

## Optional telemetry

To send telemetry to an InfluxDB 2.x instance, install `influxdb-client`. The HMI writes measurement `chair_line` to `http://localhost:8086`, organization `chair-factory`, bucket `factory`, and token `chair-demo-token` by default. Override these values with `INFLUX_URL`, `INFLUX_ORG`, `INFLUX_BUCKET`, and `INFLUX_TOKEN`. The line works without InfluxDB. Grafana can query `chairs_produced`, `rejects`, `defect_rate`, and `state` from `chair_line`.

## Files

- `prod.py` — chair components, assembly, inspection, and line simulation.
- `work_orders.py` — chair variants, order validation, and saved recipes.
- `mes.py` — thread-safe MES counters, status, traceability, and PDF report writer.
- `hmi.py` / `mes_hmi.py` — operator interface and MES entry point.
- `anim.py` / `chair_production_line.gif` — animated production-line reference.

AI was used to help create and adapt this project. Include the relevant prompts, generated outputs, corrections, and benefits in the assignment appendix, and review the implementation before submission.
