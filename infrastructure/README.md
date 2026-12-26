# Infrastructure notes

## Today

- The ESP32 uploads batches of readings to the backend's `POST /api/measurements/batch` over HTTP, with an optional
  `X-API-Key` header (`DUCKIE_API_KEY` on the backend).
- The backend stores readings in SQLite and serves the dashboards. It runs anywhere Python or Docker runs
  (`backend/Dockerfile`), e.g. a Raspberry Pi at the lake or a small cloud VM.

## Planned: AWS

| Step | Change |
|---|---|
| 1 | ESP32 publishes to an AWS IoT Core MQTT topic (`duckie/{device_id}/telemetry`) with per-device X.509 certificates instead of an API key. |
| 2 | An IoT rule forwards messages to a Lambda that applies the same validation and alert rules as the backend (`schemas.py`, `alerts.py`). |
| 3 | Readings land in S3 as daily partitioned JSON/Parquet for long-term analysis (Athena), and the latest values in DynamoDB for the dashboard. |
| 4 | Alerts go to SNS (email/SMS). |

The firmware already batches and timestamps readings at the source, so moving from HTTP to MQTT only changes the
transport in `firmware/src/telemetry.cpp`.
