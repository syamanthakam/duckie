# Duckie – Autonomous Water Monitoring Vehicle

Duckie is a small robotic boat that collects water-quality data (temperature, turbidity, pH) from lakes and
reservoirs. This repository is the software side: the **ESP32 firmware** on the boat and the **backend + dashboards**
that store, check and show the data.

> The project started as a collaboration between mechanical, electrical and software workstreams; this repo
> covers the firmware and the backend.

```mermaid
flowchart LR
    subgraph Boat["Duckie (ESP32)"]
        S["DS18B20 temperature<br/>turbidity sensor<br/>pH probe"] --> F["firmware<br/>median filtering, calibration"]
        F --> B["offline buffer<br/>(120 readings)"]
    end
    B -- "HTTP POST batches<br/>+ API key" --> API["FastAPI backend"]
    API --> DB[("SQLite")]
    API --> A["threshold alerts"]
    DB --> W["web dashboard<br/>charts, alerts, CSV"]
    DB --> C["terminal dashboard"]
    SIM["simulator<br/>(no hardware)"] -. "same API" .-> API
```

## What's here

| Folder | What it does |
|---|---|
| `firmware/` | ESP32 (Arduino/PlatformIO) firmware. Reads a DS18B20 temperature probe and analog turbidity and pH sensors, takes the median of 31 samples per reading, applies calibration, timestamps readings with NTP time, keeps them in a buffer while WiFi is down and uploads them in batches. A simulated-sensor mode runs on a bare ESP32. |
| `backend/` | FastAPI service with SQLite storage, input validation, per-device queries, stats, configurable alert thresholds, CSV export and an optional API key for devices. Ships a web dashboard, a terminal dashboard and a multi-boat simulator. |
| `infrastructure/` | Notes on the planned move to AWS IoT Core, Lambda and S3. |

## Quick start (no hardware needed)

```bash
cd backend
python -m venv .venv && source .venv/bin/activate     # Windows: .venv\Scripts\activate
pip install -r requirements.txt
uvicorn app:app --reload --port 8000
```

In a second terminal, fill it with data and watch it:

```bash
cd backend
python simulate.py --backfill-hours 12      # 12 hours of history from 2 simulated boats
python simulate.py --devices 3 --interval 2  # then live readings every 2 s
python dashboard.py --summary                # terminal summary per boat
```

Open **http://localhost:8000** for the web dashboard, and **http://localhost:8000/docs** for interactive API docs.
More detail, including curl examples, is in [RUNNING_LOCALLY.md](RUNNING_LOCALLY.md).

## API

| Method | Path | Purpose |
|---|---|---|
| `POST` | `/api/measurements` | Store one reading (returns it with any alerts) |
| `POST` | `/api/measurements/batch` | Store up to 500 readings at once, e.g. after the boat was offline |
| `GET` | `/api/measurements` | Readings, newest first; filter by `device_id`, `since`, `until`; `limit` up to 1000; `order=oldest` |
| `GET` | `/api/devices` | Every boat with its reading count, first/last seen and latest reading |
| `GET` | `/api/stats` | Min / mean / max per metric and alert count, per device or overall |
| `GET` | `/api/alerts` | Readings that crossed a threshold |
| `GET` | `/api/thresholds` | The alert limits in use |
| `GET` | `/api/export.csv` | Download readings as CSV |
| `GET` | `/health` | Liveness check with the number of stored readings |

Readings outside physically possible ranges (pH outside 0–14, negative turbidity, a timestamp in the future, etc.)
are rejected with HTTP 422 so a faulty sensor can't pollute the data.

### Configuration

All settings are environment variables:

| Variable | Default | Meaning |
|---|---|---|
| `DUCKIE_DB_PATH` | `duckie.db` | SQLite file |
| `DUCKIE_API_KEY` | *(empty)* | If set, devices must send it in the `X-API-Key` header to post data |
| `DUCKIE_PH_MIN` / `DUCKIE_PH_MAX` | `6.5` / `8.5` | pH alert range |
| `DUCKIE_TURBIDITY_MAX` | `5.0` | Turbidity alert limit (NTU) |
| `DUCKIE_TEMP_MAX` | `30.0` | Temperature alert limit (°C) |

The defaults are general guide values; set limits that suit the water you monitor.

Run with Docker:

```bash
docker build -t duckie-backend backend
docker run -p 8000:8000 -v duckie-data:/data -e DUCKIE_API_KEY=change-me duckie-backend
```

## Firmware

See [firmware/README.md](firmware/README.md) for wiring, calibration and flashing. In short:

```bash
cd firmware
cp include/config.example.h include/config.h   # then edit WiFi, backend URL, API key
pio run -t upload && pio device monitor
```

`config.h` is git-ignored so credentials never end up in the repo.

## Tests

```bash
cd backend && pip install -r requirements-dev.txt && pytest       # API, storage, validation, alerts, auth
cd firmware && pio test -e native                                  # sensor maths and offline buffer
```

## Roadmap

- Move device traffic to AWS IoT Core (MQTT) with Lambda ingestion and S3 storage (see `infrastructure/`)
- GPS track on the dashboard map (the API already accepts `lat` / `lon`)
- Deep sleep between samples for longer battery life
