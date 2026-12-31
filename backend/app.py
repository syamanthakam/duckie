"""Duckie backend: receives water-quality telemetry from the boat and serves it to dashboards.

Run:  uvicorn app:app --reload --port 8000     then open http://localhost:8000
"""
from __future__ import annotations

import asyncio
import csv
import dataclasses
import hmac
import io
import logging
from contextlib import asynccontextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Optional

from fastapi import BackgroundTasks, Depends, FastAPI, Header, HTTPException, Query, Response, status
from fastapi.responses import FileResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import ValidationError

import alerts
from db import COLUMNS, Database
from notify import Notifier
from schemas import DEVICE_ID_PATTERN, BatchIn, BatchOut, Device, Measurement, MeasurementIn, Source, Stats
from settings import Settings, get_settings

STATIC = Path(__file__).parent / "static"
OFFLINE_CHECK_SECONDS = 60
log = logging.getLogger("duckie")


def _csv_value(key: str, value):
    if isinstance(value, datetime):
        return value.isoformat()
    if key == "alerts":
        return "; ".join(value)
    return "" if value is None else value


def create_app(settings: Optional[Settings] = None, notifier: Optional[Notifier] = None) -> FastAPI:
    settings = settings or get_settings()
    db = Database(settings.db_path)
    notifier = notifier or Notifier(settings)

    def devices_with_status() -> list[dict]:
        cutoff = datetime.now(timezone.utc) - timedelta(minutes=settings.offline_after_min)
        return [{**d, "status": "online" if d["last_received"] >= cutoff else "offline"} for d in db.devices()]

    async def watch_offline() -> None:
        while True:
            try:
                await asyncio.to_thread(lambda: notifier.offline(devices_with_status()))
            except Exception:  # keep watching even if one check fails
                log.exception("Offline check failed")
            await asyncio.sleep(OFFLINE_CHECK_SECONDS)

    @asynccontextmanager
    async def lifespan(_: FastAPI):
        task = asyncio.create_task(watch_offline()) if notifier.enabled else None
        yield
        if task:
            task.cancel()

    api = FastAPI(title="Duckie Backend API", version="1.1.0", lifespan=lifespan,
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
    def dashboard():
        return FileResponse(STATIC / "index.html")

    @api.get("/health")
    def health():
        return {"status": "ok", "measurements": db.count()}

    @api.post("/api/measurements", response_model=Measurement, status_code=201, dependencies=[Depends(require_key)])
    def create_measurement(m: MeasurementIn, response: Response, background: BackgroundTasks):
        """Store one reading. Sending the same reading again returns the stored copy with status 200."""
        row = prepare(m)
        stored, _ = db.insert_many([row])
        if not stored:
            response.status_code = status.HTTP_200_OK
            return db.find(row)
        background.add_task(notifier.readings, stored)
        return stored[0]

    @api.post("/api/measurements/batch", response_model=BatchOut, status_code=201,
              dependencies=[Depends(require_key)])
    def create_batch(batch: BatchIn, background: BackgroundTasks):
        """For devices that buffer readings while offline and upload them together.

        Safe to retry: readings that are already stored are counted as duplicates. Bad readings are listed in
        `rejected` with the reason, and the good ones in the same batch are kept."""
        rows, rejected = [], []
        for i, raw in enumerate(batch.measurements):
            try:
                rows.append(prepare(MeasurementIn.model_validate(raw)))
            except ValidationError as e:
                first = e.errors()[0]
                where = ".".join(str(p) for p in first["loc"])
                rejected.append({"index": i, "error": f"{where}: {first['msg']}" if where else first["msg"]})
        stored, duplicates = db.insert_many(rows)
        background.add_task(notifier.readings, stored)
        return {"stored": len(stored), "duplicates": duplicates, "rejected": rejected,
                "alerts": sum(1 for s in stored if s["alerts"])}

    @api.get("/api/measurements", response_model=list[Measurement])
    def list_measurements(
        device_id: Optional[str] = Query(default=None, pattern=DEVICE_ID_PATTERN),
        since: Optional[datetime] = None,
        until: Optional[datetime] = None,
        limit: int = Query(default=50, ge=1, le=1000),
        order: str = Query(default="newest", pattern="^(newest|oldest)$"),
        source: Optional[Source] = None,
    ):
        """Most recent readings first (or oldest first with order=oldest), optionally for one device and time range."""
        return db.query(device_id, since, until, limit, oldest_first=order == "oldest", source=source)

    @api.get("/api/devices", response_model=list[Device])
    def list_devices():
        return devices_with_status()

    @api.get("/api/stats", response_model=Stats)
    def stats(device_id: Optional[str] = Query(default=None, pattern=DEVICE_ID_PATTERN),
              since: Optional[datetime] = None, source: Optional[Source] = None):
        return db.stats(device_id, since, source)

    @api.get("/api/alerts", response_model=list[Measurement])
    def list_alerts(device_id: Optional[str] = Query(default=None, pattern=DEVICE_ID_PATTERN),
                    limit: int = Query(default=50, ge=1, le=1000)):
        return db.query(device_id, limit=limit, alerts_only=True)

    @api.get("/api/thresholds")
    def thresholds():
        return dataclasses.asdict(settings.thresholds)

    @api.get("/api/export.csv")
    def export_csv(device_id: Optional[str] = Query(default=None, pattern=DEVICE_ID_PATTERN),
                   since: Optional[datetime] = None, until: Optional[datetime] = None,
                   source: Optional[Source] = None):
        rows = db.query(device_id, since, until, limit=1_000_000, oldest_first=True, source=source)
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
