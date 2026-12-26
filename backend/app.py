"""Duckie backend: receives water-quality telemetry from the boat and serves it to dashboards.

Run:  uvicorn app:app --reload --port 8000     then open http://localhost:8000
"""
from __future__ import annotations

import csv
import dataclasses
import hmac
import io
from datetime import datetime
from pathlib import Path
from typing import Optional

from fastapi import Depends, FastAPI, Header, HTTPException, Query, status
from fastapi.responses import FileResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles

import alerts
from db import COLUMNS, Database
from schemas import DEVICE_ID_PATTERN, BatchIn, BatchOut, Device, Measurement, MeasurementIn, Stats
from settings import Settings, get_settings

STATIC = Path(__file__).parent / "static"


def _csv_value(key: str, value):
    if isinstance(value, datetime):
        return value.isoformat()
    if key == "alerts":
        return "; ".join(value)
    return "" if value is None else value


def create_app(settings: Optional[Settings] = None) -> FastAPI:
    settings = settings or get_settings()
    db = Database(settings.db_path)
    api = FastAPI(title="Duckie Backend API", version="1.0.0",
                  description="Water-quality telemetry from Duckie boats: ingest, query, alerts and export.")

    def require_key(x_api_key: Optional[str] = Header(default=None)) -> None:
        if settings.api_key and not hmac.compare_digest(x_api_key or "", settings.api_key):
            raise HTTPException(status.HTTP_401_UNAUTHORIZED, "missing or wrong X-API-Key")

    def prepare(m: MeasurementIn) -> dict:
        row = m.model_dump()
        row["alerts"] = alerts.check(m.temperature, m.turbidity, m.ph, settings.thresholds)
        return row

    api.mount("/static", StaticFiles(directory=STATIC), name="static")

    @api.get("/", include_in_schema=False)
    async def dashboard():
        return FileResponse(STATIC / "index.html")

    @api.get("/health")
    async def health():
        return {"status": "ok", "measurements": db.count()}

    @api.post("/api/measurements", response_model=Measurement, status_code=201, dependencies=[Depends(require_key)])
    async def create_measurement(m: MeasurementIn):
        return db.insert_many([prepare(m)])[0]

    @api.post("/api/measurements/batch", response_model=BatchOut, status_code=201,
              dependencies=[Depends(require_key)])
    async def create_batch(batch: BatchIn):
        """For devices that buffer readings while offline and upload them together."""
        stored = db.insert_many([prepare(m) for m in batch.measurements])
        return {"stored": len(stored), "alerts": sum(1 for s in stored if s["alerts"])}

    @api.get("/api/measurements", response_model=list[Measurement])
    async def list_measurements(
        device_id: Optional[str] = Query(default=None, pattern=DEVICE_ID_PATTERN),
        since: Optional[datetime] = None,
        until: Optional[datetime] = None,
        limit: int = Query(default=50, ge=1, le=1000),
        order: str = Query(default="newest", pattern="^(newest|oldest)$"),
    ):
        """Most recent readings first (or oldest first with order=oldest), optionally for one device and time range."""
        return db.query(device_id, since, until, limit, oldest_first=order == "oldest")

    @api.get("/api/devices", response_model=list[Device])
    async def list_devices():
        return db.devices()

    @api.get("/api/stats", response_model=Stats)
    async def stats(device_id: Optional[str] = Query(default=None, pattern=DEVICE_ID_PATTERN),
                    since: Optional[datetime] = None):
        return db.stats(device_id, since)

    @api.get("/api/alerts", response_model=list[Measurement])
    async def list_alerts(device_id: Optional[str] = Query(default=None, pattern=DEVICE_ID_PATTERN),
                          limit: int = Query(default=50, ge=1, le=1000)):
        return db.query(device_id, limit=limit, alerts_only=True)

    @api.get("/api/thresholds")
    async def thresholds():
        return dataclasses.asdict(settings.thresholds)

    @api.get("/api/export.csv")
    async def export_csv(device_id: Optional[str] = Query(default=None, pattern=DEVICE_ID_PATTERN),
                         since: Optional[datetime] = None, until: Optional[datetime] = None):
        rows = db.query(device_id, since, until, limit=1_000_000, oldest_first=True)
        buf = io.StringIO()
        w = csv.writer(buf)
        w.writerow(COLUMNS)
        for r in rows:
            w.writerow([_csv_value(k, r[k]) for k in COLUMNS])
        buf.seek(0)
        name = f"duckie-{device_id or 'all'}.csv"
        return StreamingResponse(iter([buf.getvalue()]), media_type="text/csv",
                                 headers={"Content-Disposition": f'attachment; filename="{name}"'})

    return api


app = create_app()
