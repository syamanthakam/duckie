# Running Duckie locally

Everything below works without any hardware.

## 1. Start the backend

```bash
cd backend
python -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -r requirements.txt
uvicorn app:app --reload --port 8000
```

Data is stored in `backend/duckie.db` (SQLite), so it survives restarts. Delete the file to start fresh.

- Web dashboard: http://localhost:8000
- Interactive API docs: http://localhost:8000/docs

## 2. Add data

**Simulated boats** (recommended):

```bash
python simulate.py --backfill-hours 24 --every-minutes 5   # a day of history, uploaded in batches
python simulate.py --devices 3 --interval 2                # live readings until Ctrl+C
```

The simulator drifts values slowly and now and then creates a pollution event (turbidity up, pH down), so you'll
see alerts on the dashboard.

**By hand with curl:**

```bash
curl -X POST http://localhost:8000/api/measurements \
  -H "Content-Type: application/json" \
  -d '{"device_id": "duckie-sim-001", "temperature": 23.5, "turbidity": 2.8, "ph": 7.0}'
```

The response is the stored reading, including any alerts.

## 3. Look at it

```bash
python dashboard.py                       # latest 10 readings, alerts in red
python dashboard.py --device duckie-sim-001 --limit 20
python dashboard.py --summary             # min / mean / max per boat
python dashboard.py --watch 5             # refresh every 5 s
```

```bash
curl "http://localhost:8000/api/measurements?device_id=duckie-sim-001&limit=5"
curl "http://localhost:8000/api/stats?device_id=duckie-sim-001"
curl "http://localhost:8000/api/alerts"
curl -o readings.csv "http://localhost:8000/api/export.csv"
```

## 4. Require an API key for devices (optional)

```bash
DUCKIE_API_KEY=change-me uvicorn app:app --port 8000          # Windows PowerShell: $env:DUCKIE_API_KEY="change-me"
python simulate.py --api-key change-me
```

Posting without the key now returns 401; reading data stays open for the dashboards.

## 5. Run the tests

```bash
pip install -r requirements-dev.txt
pytest -q
```
