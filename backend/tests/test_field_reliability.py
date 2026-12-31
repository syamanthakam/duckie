"""What happens when things go wrong on the water: lost replies, broken probes, quiet boats, old databases."""
import sqlite3
from datetime import datetime, timedelta, timezone

import pytest
import requests
from fastapi.testclient import TestClient

from app import create_app
from db import Database
from notify import Notifier
from settings import Settings, Thresholds

T0 = datetime(2026, 6, 1, 12, 0, tzinfo=timezone.utc)
HOOK = "https://hooks.example/secret"


def settings(tmp_path, **kw):
    return Settings(**{"db_path": str(tmp_path / "t.db"), "api_key": "", "thresholds": Thresholds(),
                       "webhook_url": "", **kw})


@pytest.fixture()
def client(tmp_path):
    return TestClient(create_app(settings(tmp_path)))


def reading(i=0, **kw):
    return {"device_id": "boat", "temperature": 20.0, "turbidity": 1.0, "ph": 7.0, "source": "sensor",
            "timestamp": (T0 + timedelta(seconds=30 * i)).isoformat(), **kw}


def post_batch(client, rows):
    r = client.post("/api/measurements/batch", json={"measurements": rows})
    assert r.status_code == 201
    return r.json()


# ---- retries

def test_retrying_a_batch_does_not_store_it_twice(client):
    rows = [reading(i) for i in range(10)]
    assert post_batch(client, rows)["stored"] == 10
    again = post_batch(client, rows + [reading(10)])
    assert (again["stored"], again["duplicates"]) == (1, 10)
    assert client.get("/health").json()["measurements"] == 11


def test_retrying_a_single_reading_returns_the_stored_copy(client):
    first = client.post("/api/measurements", json=reading())
    second = client.post("/api/measurements", json=reading())
    assert (first.status_code, second.status_code) == (201, 200)
    assert first.json()["id"] == second.json()["id"]


def test_different_readings_in_the_same_second_are_both_kept(client):
    assert post_batch(client, [reading(), reading(ph=7.1)])["stored"] == 2


def test_readings_without_a_timestamp_are_never_treated_as_duplicates(client):
    row = {k: v for k, v in reading().items() if k != "timestamp"}
    assert post_batch(client, [row, row])["stored"] == 2


# ---- bad readings and broken sensors

def test_one_bad_reading_does_not_lose_the_rest(client):
    rows = [reading(i) for i in range(50)]
    rows[7]["ph"] = 15
    rows[9] = "garbage"
    out = post_batch(client, rows)
    assert out["stored"] == 48
    assert [r["index"] for r in out["rejected"]] == [7, 9]
    assert out["rejected"][0]["error"].startswith("ph:")


def test_a_failed_sensor_does_not_lose_the_others(client):
    row = reading(turbidity=12.0)
    del row["ph"]
    stored = client.post("/api/measurements", json=row).json()
    assert stored["ph"] is None and stored["temperature"] == 20.0
    assert stored["alerts"] == ["turbidity 12.0 NTU above 5.0"]
    stats = client.get("/api/stats").json()
    assert stats["count"] == 1 and stats["ph"] is None and stats["temperature"]["mean"] == 20.0
    assert ",,2026-06-01" in client.get("/api/export.csv").text  # empty cell, not "None"


def test_a_reading_with_no_values_is_rejected(client):
    assert client.post("/api/measurements", json=reading(temperature=None, turbidity=None, ph=None)).status_code == 422


# ---- telling real data from simulated data

def test_source_is_stored_and_can_be_filtered(client):
    old_firmware = {k: v for k, v in reading(2).items() if k != "source"}
    post_batch(client, [reading(0, temperature=10.0), reading(1, source="simulated"), old_firmware])
    assert [m["source"] for m in client.get("/api/measurements", params={"order": "oldest"}).json()] == \
        ["sensor", "simulated", "unknown"]
    only = {"source": "sensor"}
    assert len(client.get("/api/measurements", params=only).json()) == 1
    assert client.get("/api/stats", params=only).json()["temperature"]["max"] == 10.0
    assert len(client.get("/api/export.csv", params=only).text.strip().splitlines()) == 2
    assert client.post("/api/measurements", json=reading(3, source="made-up")).status_code == 422


# ---- upgrading an existing database

def make_v1(path):
    c = sqlite3.connect(path)
    c.executescript("""
        CREATE TABLE measurements (id INTEGER PRIMARY KEY AUTOINCREMENT, device_id TEXT NOT NULL,
            temperature REAL NOT NULL, turbidity REAL NOT NULL, ph REAL NOT NULL, timestamp TEXT NOT NULL,
            received_at TEXT NOT NULL, battery_v REAL, lat REAL, lon REAL, alerts TEXT NOT NULL DEFAULT '[]');
        CREATE INDEX idx_measurements_device_time ON measurements (device_id, timestamp);
        CREATE INDEX idx_measurements_time ON measurements (timestamp);
        INSERT INTO measurements VALUES (41,'old',20,1,7,'2026-06-01T12:00:00.000000Z','2026-06-01T12:00:01.000000Z',
            4.1,43.1,-89.4,'["pH 5.90 below 6.5"]');
        INSERT INTO measurements VALUES (42,'old',20,1,7,'2026-06-01T12:00:00.000000Z','2026-06-01T12:00:01.000000Z',
            NULL,NULL,NULL,'[]');""")
    c.commit()
    c.close()


def test_upgrade_keeps_every_reading(tmp_path):
    path = str(tmp_path / "v1.db")
    make_v1(path)
    for _ in range(2):  # the second start must change nothing
        rows = Database(path).query(oldest_first=True)
        assert [r["id"] for r in rows] == [41, 42]
    assert rows[0]["lat"] == 43.1 and rows[0]["alerts"] == ["pH 5.90 below 6.5"] and rows[0]["source"] == "unknown"
    stored, _ = Database(path).insert_many([{"device_id": "old", "temperature": None, "turbidity": 1.0, "ph": 7.0}])
    assert stored[0]["id"] == 43


def test_failed_upgrade_leaves_the_old_database_untouched(tmp_path, monkeypatch):
    path = str(tmp_path / "v1.db")
    make_v1(path)
    monkeypatch.setattr("db.INDEXES", ("CREATE INDEX broken ON nowhere (x)",))
    with pytest.raises(sqlite3.OperationalError):
        Database(path)
    c = sqlite3.connect(path)
    assert c.execute("SELECT COUNT(*) FROM measurements").fetchone()[0] == 2
    assert c.execute("SELECT name FROM sqlite_master WHERE name = 'measurements_v1'").fetchone() is None
    c.close()


def test_refuses_a_database_from_a_newer_version(tmp_path):
    path = str(tmp_path / "new.db")
    c = sqlite3.connect(path)
    c.execute("PRAGMA user_version = 99")
    c.close()
    with pytest.raises(RuntimeError, match="newer Duckie"):
        Database(path)


# ---- notifications

class Outbox:
    def __init__(self):
        self.sent, self.fail = [], False

    def __call__(self, url, text):
        if self.fail:
            raise requests.ConnectionError(f"can't reach {url}")
        self.sent.append(text)


def alert_row(at, **kw):
    return {"device_id": "boat", "source": "sensor", "timestamp": at, "alerts": ["pH 5.90 below 6.5"], **kw}


def test_repeated_alerts_send_one_message_per_cooldown(tmp_path):
    out = Outbox()
    n = Notifier(settings(tmp_path, webhook_url=HOOK, alert_cooldown_min=60), out)
    for minute in (0, 1, 59, 61):
        now = T0 + timedelta(minutes=minute)
        n.readings([alert_row(now)], now=now)
    assert out.sent == ["Duckie boat: pH 5.90 below 6.5"] * 2


def test_old_and_simulated_alerts_are_not_announced(tmp_path):
    out = Outbox()
    n = Notifier(settings(tmp_path, webhook_url=HOOK), out)
    n.readings([alert_row(T0 - timedelta(hours=3)), alert_row(T0, source="simulated")], now=T0)
    assert out.sent == []


def test_failed_delivery_is_retried_and_does_not_leak_the_url(tmp_path, caplog):
    out = Outbox()
    out.fail = True
    n = Notifier(settings(tmp_path, webhook_url=HOOK), out)
    assert n.readings([alert_row(T0)], now=T0) == 0
    assert "Couldn't deliver" in caplog.text and "secret" not in caplog.text
    out.fail = False
    assert n.readings([alert_row(T0)], now=T0) == 1


def test_offline_and_back_online_are_announced_once(tmp_path):
    out = Outbox()
    n = Notifier(settings(tmp_path, webhook_url=HOOK), out)

    def check(status):
        n.offline([{"device_id": "boat", "status": status, "latest": {"source": "sensor"}}])

    for status in ("online", "offline", "offline", "online", "online"):
        check(status)
    assert out.sent == ["Duckie boat: no data for over 10 minutes", "Duckie boat: back online"]


def test_posting_a_bad_reading_reaches_the_webhook(tmp_path):
    out = Outbox()
    s = settings(tmp_path, webhook_url=HOOK)
    c = TestClient(create_app(s, Notifier(s, out)))
    now = datetime.now(timezone.utc).isoformat()
    assert c.post("/api/measurements", json=reading(ph=5.9, timestamp=now)).status_code == 201
    assert out.sent == ["Duckie boat: pH 5.90 below 6.5"]


def test_device_status_uses_arrival_time(tmp_path):
    c = TestClient(create_app(settings(tmp_path)))
    c.post("/api/measurements", json=reading())  # taken months ago, received just now
    assert c.get("/api/devices").json()[0]["status"] == "online"
    c = TestClient(create_app(settings(tmp_path, offline_after_min=0)))
    assert c.get("/api/devices").json()[0]["status"] == "offline"
