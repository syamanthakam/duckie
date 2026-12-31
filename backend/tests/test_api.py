import csv
import io
from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient

from app import create_app
from settings import Settings, Thresholds


@pytest.fixture()
def client(tmp_path):
    return TestClient(create_app(Settings(db_path=str(tmp_path / "test.db"), api_key="", thresholds=Thresholds())))


def reading(**kw):
    base = {"device_id": "duckie-sim-001", "temperature": 21.0, "turbidity": 1.5, "ph": 7.2}
    return {**base, **kw}


def test_health_and_dashboard(client):
    assert client.get("/health").json() == {"status": "ok", "measurements": 0}
    page = client.get("/")
    assert page.status_code == 200 and "Duckie" in page.text


def test_post_and_list_newest_first(client):
    for t in (20.0, 21.0, 22.0):
        r = client.post("/api/measurements", json=reading(temperature=t))
        assert r.status_code == 201
        assert r.json()["alerts"] == []
    data = client.get("/api/measurements", params={"limit": 2}).json()
    assert [m["temperature"] for m in data] == [22.0, 21.0]
    oldest = client.get("/api/measurements", params={"order": "oldest"}).json()
    assert [m["temperature"] for m in oldest] == [20.0, 21.0, 22.0]


def test_storage_survives_restart(tmp_path):
    s = Settings(db_path=str(tmp_path / "keep.db"), api_key="", thresholds=Thresholds())
    TestClient(create_app(s)).post("/api/measurements", json=reading())
    assert TestClient(create_app(s)).get("/health").json()["measurements"] == 1


@pytest.mark.parametrize("bad", [
    {"ph": 15}, {"ph": -1}, {"turbidity": -2}, {"temperature": 99},
    {"device_id": "has spaces"}, {"device_id": ""},
    {"timestamp": (datetime.now(timezone.utc) + timedelta(days=1)).isoformat()},
])
def test_rejects_impossible_readings(client, bad):
    assert client.post("/api/measurements", json=reading(**bad)).status_code == 422


def test_alerts_raised_and_listed(client):
    r = client.post("/api/measurements", json=reading(ph=5.9, turbidity=12.0))
    assert r.json()["alerts"] == ["pH 5.90 below 6.5", "turbidity 12.0 NTU above 5.0"]
    client.post("/api/measurements", json=reading())
    listed = client.get("/api/alerts").json()
    assert len(listed) == 1 and listed[0]["ph"] == 5.9


def test_batch_upload_with_device_timestamps(client):
    t0 = datetime(2026, 6, 1, 12, 0, tzinfo=timezone.utc)
    batch = {"measurements": [reading(timestamp=(t0 + timedelta(minutes=i)).isoformat(), ph=7 + i / 10)
                              for i in range(5)]}
    out = client.post("/api/measurements/batch", json=batch).json()
    assert out == {"stored": 5, "duplicates": 0, "alerts": 0, "rejected": []}
    window = client.get("/api/measurements", params={
        "since": (t0 + timedelta(minutes=1)).isoformat(), "until": (t0 + timedelta(minutes=3)).isoformat(),
        "order": "oldest"}).json()
    assert [m["ph"] for m in window] == [7.1, 7.2, 7.3]


def test_batch_limits(client):
    assert client.post("/api/measurements/batch", json={"measurements": []}).status_code == 422
    assert client.post("/api/measurements/batch",
                       json={"measurements": [reading()] * 501}).status_code == 422


def test_devices_and_stats(client):
    client.post("/api/measurements", json=reading(device_id="a", temperature=10.0, ph=7.0))
    client.post("/api/measurements", json=reading(device_id="a", temperature=20.0, ph=9.0))
    client.post("/api/measurements", json=reading(device_id="b", temperature=15.0))
    devices = {d["device_id"]: d for d in client.get("/api/devices").json()}
    assert devices["a"]["measurements"] == 2 and devices["a"]["latest"]["temperature"] == 20.0
    st = client.get("/api/stats", params={"device_id": "a"}).json()
    assert st["count"] == 2 and st["temperature"] == {"min": 10.0, "max": 20.0, "mean": 15.0}
    assert st["alert_count"] == 1
    assert client.get("/api/stats", params={"device_id": "nobody"}).json()["temperature"] is None


def test_csv_export(client):
    client.post("/api/measurements", json=reading(ph=9.1))
    r = client.get("/api/export.csv")
    assert r.headers["content-type"].startswith("text/csv")
    rows = list(csv.DictReader(io.StringIO(r.text)))
    assert len(rows) == 1 and rows[0]["ph"] == "9.1" and "above" in rows[0]["alerts"]


def test_api_key_required_when_set(tmp_path):
    c = TestClient(create_app(Settings(db_path=str(tmp_path / "k.db"), api_key="s3cret", thresholds=Thresholds())))
    assert c.post("/api/measurements", json=reading()).status_code == 401
    assert c.post("/api/measurements", json=reading(), headers={"X-API-Key": "wrong"}).status_code == 401
    assert c.post("/api/measurements", json=reading(), headers={"X-API-Key": "s3cret"}).status_code == 201
    assert c.get("/api/measurements").status_code == 200  # reading stays open


def test_custom_thresholds(tmp_path):
    c = TestClient(create_app(Settings(db_path=str(tmp_path / "t.db"), api_key="",
                                       thresholds=Thresholds(ph_min=7.0, ph_max=7.5, turbidity_max=1.0,
                                                             temperature_max=20.0))))
    assert len(c.post("/api/measurements", json=reading()).json()["alerts"]) == 2
    assert c.get("/api/thresholds").json()["ph_min"] == 7.0


def test_times_without_timezone_are_utc(client):
    client.post("/api/measurements", json=reading(timestamp="2026-06-01T12:00:00Z"))
    assert len(client.get("/api/measurements", params={"since": "2026-06-01T11:59:00"}).json()) == 1
    assert client.get("/api/measurements", params={"since": "2026-06-01T12:01:00"}).json() == []
