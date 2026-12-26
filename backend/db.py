"""SQLite storage for measurements. Uses only the standard library, so there's nothing extra to install."""
from __future__ import annotations

import json
import sqlite3
import threading
from contextlib import contextmanager
from datetime import datetime, timezone
from typing import Iterator, Optional

SCHEMA = """
CREATE TABLE IF NOT EXISTS measurements (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    device_id   TEXT    NOT NULL,
    temperature REAL    NOT NULL,
    turbidity   REAL    NOT NULL,
    ph          REAL    NOT NULL,
    timestamp   TEXT    NOT NULL,   -- ISO 8601, UTC
    received_at TEXT    NOT NULL,   -- ISO 8601, UTC
    battery_v   REAL,
    lat         REAL,
    lon         REAL,
    alerts      TEXT    NOT NULL DEFAULT '[]'
);
CREATE INDEX IF NOT EXISTS idx_measurements_device_time ON measurements (device_id, timestamp);
CREATE INDEX IF NOT EXISTS idx_measurements_time ON measurements (timestamp);
"""

COLUMNS = ("id", "device_id", "temperature", "turbidity", "ph", "timestamp", "received_at",
           "battery_v", "lat", "lon", "alerts")


def _iso(dt: datetime) -> str:
    # Fixed-width UTC strings sort correctly as text, which keeps time-range queries simple.
    # A time without a timezone is taken to be UTC, like everything else in this API.
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%fZ")


def _parse(s: str) -> datetime:
    return datetime.strptime(s, "%Y-%m-%dT%H:%M:%S.%fZ").replace(tzinfo=timezone.utc)


def _row(r: sqlite3.Row) -> dict:
    d = dict(r)
    d["alerts"] = json.loads(d["alerts"] or "[]")
    d["timestamp"], d["received_at"] = _parse(d["timestamp"]), _parse(d["received_at"])
    return d


class Database:
    def __init__(self, path: str):
        self.path = path
        self._lock = threading.Lock()
        with self._connect() as c:
            c.executescript(SCHEMA)

    @contextmanager
    def _connect(self) -> Iterator[sqlite3.Connection]:
        conn = sqlite3.connect(self.path, timeout=10)
        conn.row_factory = sqlite3.Row
        try:
            if self.path != ":memory:":
                conn.execute("PRAGMA journal_mode=WAL")
            yield conn
            conn.commit()
        finally:
            conn.close()

    # ------------------------------------------------------------------ writes

    def insert_many(self, rows: list[dict]) -> list[dict]:
        now = datetime.now(timezone.utc)
        stored = []
        with self._lock, self._connect() as c:
            for r in rows:
                ts = r.get("timestamp") or now
                cur = c.execute(
                    "INSERT INTO measurements (device_id, temperature, turbidity, ph, timestamp, received_at,"
                    " battery_v, lat, lon, alerts) VALUES (?,?,?,?,?,?,?,?,?,?)",
                    (r["device_id"], r["temperature"], r["turbidity"], r["ph"], _iso(ts), _iso(now),
                     r.get("battery_v"), r.get("lat"), r.get("lon"), json.dumps(r.get("alerts", []))),
                )
                stored.append({**r, "id": cur.lastrowid, "timestamp": ts, "received_at": now})
        return stored

    # ------------------------------------------------------------------ reads

    @staticmethod
    def _where(device_id: Optional[str], since: Optional[datetime], until: Optional[datetime],
               alerts_only: bool = False) -> tuple[str, list]:
        clauses, args = [], []
        if device_id:
            clauses.append("device_id = ?")
            args.append(device_id)
        if since:
            clauses.append("timestamp >= ?")
            args.append(_iso(since))
        if until:
            clauses.append("timestamp <= ?")
            args.append(_iso(until))
        if alerts_only:
            clauses.append("alerts != '[]'")
        return (" WHERE " + " AND ".join(clauses)) if clauses else "", args

    def query(self, device_id: Optional[str] = None, since: Optional[datetime] = None,
              until: Optional[datetime] = None, limit: int = 50, alerts_only: bool = False,
              oldest_first: bool = False) -> list[dict]:
        where, args = self._where(device_id, since, until, alerts_only)
        order = "ASC" if oldest_first else "DESC"
        with self._connect() as c:
            rows = c.execute(f"SELECT * FROM measurements{where} ORDER BY timestamp {order}, id {order} LIMIT ?",
                             (*args, limit)).fetchall()
        return [_row(r) for r in rows]

    def devices(self) -> list[dict]:
        with self._connect() as c:
            summary = c.execute(
                "SELECT device_id, COUNT(*) AS n, MIN(timestamp) AS first_seen, MAX(timestamp) AS last_seen "
                "FROM measurements GROUP BY device_id ORDER BY last_seen DESC").fetchall()
            out = []
            for s in summary:
                latest = c.execute("SELECT * FROM measurements WHERE device_id = ? ORDER BY timestamp DESC, id DESC "
                                   "LIMIT 1", (s["device_id"],)).fetchone()
                out.append({"device_id": s["device_id"], "measurements": s["n"],
                            "first_seen": _parse(s["first_seen"]), "last_seen": _parse(s["last_seen"]),
                            "latest": _row(latest)})
        return out

    def stats(self, device_id: Optional[str] = None, since: Optional[datetime] = None) -> dict:
        where, args = self._where(device_id, since, None)
        with self._connect() as c:
            r = c.execute(
                "SELECT COUNT(*) AS n,"
                " MIN(temperature) AS tmin, MAX(temperature) AS tmax, AVG(temperature) AS tavg,"
                " MIN(turbidity) AS umin, MAX(turbidity) AS umax, AVG(turbidity) AS uavg,"
                " MIN(ph) AS pmin, MAX(ph) AS pmax, AVG(ph) AS pavg,"
                " SUM(CASE WHEN alerts != '[]' THEN 1 ELSE 0 END) AS alerts"
                f" FROM measurements{where}", args).fetchone()
        n = r["n"] or 0

        def m(lo, hi, avg):
            return None if not n else {"min": round(lo, 3), "max": round(hi, 3), "mean": round(avg, 3)}

        return {"device_id": device_id, "count": n, "since": since,
                "temperature": m(r["tmin"], r["tmax"], r["tavg"]),
                "turbidity": m(r["umin"], r["umax"], r["uavg"]),
                "ph": m(r["pmin"], r["pmax"], r["pavg"]),
                "alert_count": r["alerts"] or 0}

    def count(self) -> int:
        with self._connect() as c:
            return c.execute("SELECT COUNT(*) FROM measurements").fetchone()[0]
