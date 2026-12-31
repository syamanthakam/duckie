"""SQLite storage for measurements. Uses only the standard library, so there's nothing extra to install."""
from __future__ import annotations

import json
import sqlite3
import threading
from contextlib import contextmanager
from datetime import datetime, timezone
from typing import Iterator, Optional

SCHEMA_VERSION = 2

CREATE_TABLE = """
CREATE TABLE measurements (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    device_id   TEXT    NOT NULL,
    temperature REAL,               -- NULL when that sensor failed
    turbidity   REAL,
    ph          REAL,
    timestamp   TEXT    NOT NULL,   -- ISO 8601, UTC
    received_at TEXT    NOT NULL,   -- ISO 8601, UTC
    battery_v   REAL,
    lat         REAL,
    lon         REAL,
    alerts      TEXT    NOT NULL DEFAULT '[]',
    source      TEXT    NOT NULL DEFAULT 'unknown',
    dedupe_key  TEXT    UNIQUE      -- NULL when the device sent no timestamp
)
"""
INDEXES = (
    "CREATE INDEX IF NOT EXISTS idx_measurements_device_time ON measurements (device_id, timestamp)",
    "CREATE INDEX IF NOT EXISTS idx_measurements_time ON measurements (timestamp)",
    "CREATE INDEX IF NOT EXISTS idx_measurements_received ON measurements (device_id, received_at)",
)
V1_COLUMNS = ("id, device_id, temperature, turbidity, ph, timestamp, received_at, battery_v, lat, lon, alerts")

COLUMNS = ("id", "device_id", "temperature", "turbidity", "ph", "timestamp", "received_at",
           "battery_v", "lat", "lon", "alerts", "source")


def _iso(dt: datetime) -> str:
    # Fixed-width UTC strings sort correctly as text, which keeps time-range queries simple.
    # A time without a timezone is taken to be UTC, like everything else in this API.
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%fZ")


def _dedupe_key(r: dict) -> Optional[str]:
    """Identifies a reading, so the same one uploaded twice (its reply got lost) is stored once.

    The values are part of the key: two different readings in the same second are both kept."""
    if not r.get("timestamp"):
        return None
    return "|".join([r["device_id"], _iso(r["timestamp"]), *(repr(r.get(k)) for k in ("temperature", "turbidity", "ph"))])


def _parse(s: str) -> datetime:
    return datetime.strptime(s, "%Y-%m-%dT%H:%M:%S.%fZ").replace(tzinfo=timezone.utc)


def _row(r: sqlite3.Row) -> dict:
    d = dict(r)
    d.pop("dedupe_key", None)
    d["alerts"] = json.loads(d["alerts"] or "[]")
    d["timestamp"], d["received_at"] = _parse(d["timestamp"]), _parse(d["received_at"])
    return d


class Database:
    def __init__(self, path: str):
        self.path = path
        self._lock = threading.Lock()
        with self._connect() as c:
            self._migrate(c)

    @staticmethod
    def _migrate(c: sqlite3.Connection) -> None:
        """Create the tables, or upgrade a version 1 database without losing any readings.

        It all happens in one transaction: if anything fails, the old database is left as it was."""
        c.execute("BEGIN IMMEDIATE")
        version = c.execute("PRAGMA user_version").fetchone()[0]
        if version > SCHEMA_VERSION:
            raise RuntimeError(f"This database is from a newer Duckie (schema {version}); update the backend.")
        if version < SCHEMA_VERSION:
            old = c.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='measurements'").fetchone()
            if old:
                c.execute("ALTER TABLE measurements RENAME TO measurements_v1")
            c.execute(CREATE_TABLE)
            if old:
                c.execute(f"INSERT INTO measurements ({V1_COLUMNS}) SELECT {V1_COLUMNS} FROM measurements_v1")
                c.execute("DROP TABLE measurements_v1")  # its indexes go with it
            for sql in INDEXES:
                c.execute(sql)
            c.execute(f"PRAGMA user_version = {SCHEMA_VERSION}")

    @contextmanager
    def _connect(self) -> Iterator[sqlite3.Connection]:
        conn = sqlite3.connect(self.path, timeout=10)
        conn.row_factory = sqlite3.Row
        try:
            if self.path != ":memory:":
                conn.execute("PRAGMA journal_mode=WAL")
            yield conn
            conn.commit()
        except BaseException:
            conn.rollback()
            raise
        finally:
            conn.close()

    # ------------------------------------------------------------------ writes

    def insert_many(self, rows: list[dict]) -> tuple[list[dict], int]:
        """Store readings. Returns the new ones and how many were already stored."""
        now = datetime.now(timezone.utc)
        stored, duplicates = [], 0
        with self._lock, self._connect() as c:
            for r in rows:
                ts = r.get("timestamp") or now
                cur = c.execute(
                    "INSERT INTO measurements (device_id, temperature, turbidity, ph, timestamp, received_at,"
                    " battery_v, lat, lon, alerts, source, dedupe_key) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)"
                    " ON CONFLICT (dedupe_key) DO NOTHING",
                    (r["device_id"], r["temperature"], r["turbidity"], r["ph"], _iso(ts), _iso(now),
                     r.get("battery_v"), r.get("lat"), r.get("lon"), json.dumps(r.get("alerts", [])),
                     r.get("source", "unknown"), _dedupe_key(r)),
                )
                if cur.rowcount == 0:
                    duplicates += 1
                    continue
                stored.append({**r, "id": cur.lastrowid, "timestamp": ts, "received_at": now})
        return stored, duplicates

    def find(self, r: dict) -> Optional[dict]:
        """The stored copy of a reading that insert_many reported as a duplicate."""
        with self._connect() as c:
            row = c.execute("SELECT * FROM measurements WHERE dedupe_key = ?", (_dedupe_key(r),)).fetchone()
        return _row(row) if row else None

    # ------------------------------------------------------------------ reads

    @staticmethod
    def _where(device_id: Optional[str], since: Optional[datetime], until: Optional[datetime],
               alerts_only: bool = False, source: Optional[str] = None) -> tuple[str, list]:
        clauses, args = [], []
        if device_id:
            clauses.append("device_id = ?")
            args.append(device_id)
        if source:
            clauses.append("source = ?")
            args.append(source)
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
              oldest_first: bool = False, source: Optional[str] = None) -> list[dict]:
        where, args = self._where(device_id, since, until, alerts_only, source)
        order = "ASC" if oldest_first else "DESC"
        with self._connect() as c:
            rows = c.execute(f"SELECT * FROM measurements{where} ORDER BY timestamp {order}, id {order} LIMIT ?",
                             (*args, limit)).fetchall()
        return [_row(r) for r in rows]

    def devices(self) -> list[dict]:
        with self._connect() as c:
            summary = c.execute(
                "SELECT device_id, COUNT(*) AS n, MIN(timestamp) AS first_seen, MAX(timestamp) AS last_seen, "
                "MAX(received_at) AS last_received "
                "FROM measurements GROUP BY device_id ORDER BY last_seen DESC").fetchall()
            out = []
            for s in summary:
                latest = c.execute("SELECT * FROM measurements WHERE device_id = ? ORDER BY timestamp DESC, id DESC "
                                   "LIMIT 1", (s["device_id"],)).fetchone()
                out.append({"device_id": s["device_id"], "measurements": s["n"],
                            "first_seen": _parse(s["first_seen"]), "last_seen": _parse(s["last_seen"]),
                            "last_received": _parse(s["last_received"]),
                            "latest": _row(latest)})
        return out

    def stats(self, device_id: Optional[str] = None, since: Optional[datetime] = None,
              source: Optional[str] = None) -> dict:
        where, args = self._where(device_id, since, None, source=source)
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
            return None if avg is None else {"min": round(lo, 3), "max": round(hi, 3), "mean": round(avg, 3)}

        return {"device_id": device_id, "count": n, "since": since,
                "temperature": m(r["tmin"], r["tmax"], r["tavg"]),
                "turbidity": m(r["umin"], r["umax"], r["uavg"]),
                "ph": m(r["pmin"], r["pmax"], r["pavg"]),
                "alert_count": r["alerts"] or 0}

    def count(self) -> int:
        with self._connect() as c:
            return c.execute("SELECT COUNT(*) FROM measurements").fetchone()[0]
