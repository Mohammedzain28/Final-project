# Chair Production Line

A Python simulation of a chair manufacturing line. It makes and inspects four components - seat, backrest, legs, and fasteners - before assembly, final inspection, packaging, and shipment. The operator HMI displays output, rejects, yield, throughput, the current process step, and a defect log.

## Run the simulation

Requires Python 3.10+ and a desktop session with Tkinter.

```powershell
python hmi.py
```

Run `python prod.py` for a terminal simulation. Run `python anim.py` to regenerate `chair_production_line.gif` (requires `matplotlib` and `Pillow`).

## E10 Docker, InfluxDB, and Grafana

The E10 stack simulates a hot press used for chair seat and backrest production, machine vibration, production state, and energy use. The chair sensor producer writes to InfluxDB; the HMI writes actual chair and reject counts to the same database. Grafana provisions a dashboard with production, reject, press-temperature, vibration, energy, and machine-state panels.

Start the stack from the `e10` directory:

```powershell
Set-Location e10
docker compose up --build -d
```

Open Grafana at <http://localhost:3000> and sign in with `admin` / `table-demo-password`. The provisioned dashboard is **[Chair E10 Production Line](http://localhost:3000/d/chair-e10/chair-e10-production-line)**. InfluxDB is available at <http://localhost:8086>. The production producer runs in the Docker container named `chair-e10`.

The default credentials and token are for local coursework/demo use only. Set `GRAFANA_USER`, `GRAFANA_PASSWORD`, `INFLUX_USERNAME`, `INFLUX_PASSWORD`, and `INFLUX_TOKEN` before starting the stack if you need different values. Keep those values private, and use the same `INFLUX_*` values when running the HMI. The demo ports bind to localhost only.

When the stack is running, return to the project root, install the optional InfluxDB client into the Python environment used for the HMI, and run `python hmi.py`:

```powershell
Set-Location ..
python -m pip install influxdb-client
python hmi.py
```

The HMI connects to `http://localhost:8086`, organization `chair-factory`, bucket `factory`, and token `table-demo-token` by default. Override these with `INFLUX_URL`, `INFLUX_ORG`, `INFLUX_BUCKET`, and `INFLUX_TOKEN`. If the client is not installed, the production simulation works without telemetry; chair counts will not appear in Grafana until HMI telemetry is enabled.

Stop the Docker services from `e10` with:

```powershell
docker compose down
```

Persistent InfluxDB and Grafana data are kept in Docker volumes. To remove stored data as well, use `docker compose down --volumes`.

## Files

- `prod.py` - chair components, stations, quality control, and production logic.
- `hmi.py` - operator interface and optional InfluxDB writer.
- `anim.py` - production-line animation generator.
- `chair_production_line.gif` - generated chair-line animation.
- `e10/producer.py` - E10 sensor and hot-press simulation.
- `e10/docker-compose.yml` - InfluxDB, Grafana, and `chair-e10` container configuration.
- `e10/grafana/` - provisioned InfluxDB datasource and chair production dashboard.

AI was used to help create and adapt this project. Review the code and include the AI-use disclosure, relevant prompts, corrections, and benefits in the assignment appendix.
