"""Simulate one or more Duckie boats so you can test everything without hardware.

Live mode (posts a reading per device every few seconds):
    python simulate.py --devices 3 --interval 2

Backfill mode (uploads the last N hours of history in batches, like a boat that was offline):
    python simulate.py --backfill-hours 24 --every-minutes 5

Readings drift slowly like real water, with occasional events (runoff, algae) that trigger alerts.
"""
from __future__ import annotations

import argparse
import math
import random
import time
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

import requests


@dataclass
class Boat:
    device_id: str
    temperature: float
    turbidity: float
    ph: float
    battery_v: float = 4.15
    event_left: int = 0  # readings left in the current pollution event

    def step(self, t: datetime, rng: random.Random) -> dict:
        # Daily temperature cycle plus a slow random walk.
        hour = t.hour + t.minute / 60
        daily = 1.5 * math.sin((hour - 9) / 24 * 2 * math.pi)
        self.temperature += rng.gauss(0, 0.05)
        self.turbidity = max(0.1, self.turbidity + rng.gauss(0, 0.08) - 0.02 * (self.turbidity - 1.5))
        self.ph += rng.gauss(0, 0.01) - 0.01 * (self.ph - 7.4)
        if self.event_left == 0 and rng.random() < 0.01:
            self.event_left = rng.randint(5, 20)
        bump = 0.0
        if self.event_left:
            self.event_left -= 1
            bump = 1.0
        self.battery_v = max(3.3, self.battery_v - 0.0005)
        return {
            "device_id": self.device_id,
            "temperature": round(self.temperature + daily, 2),
            "turbidity": round(self.turbidity + bump * rng.uniform(4, 12), 2),
            "ph": round(min(14, max(0, self.ph - bump * rng.uniform(0.8, 1.6))), 2),
            "source": "simulated",
            "battery_v": round(self.battery_v, 3),
            "timestamp": t.isoformat(),
        }


def make_boats(n: int, seed: int) -> tuple[list[Boat], random.Random]:
    rng = random.Random(seed)
    boats = [Boat(f"duckie-sim-{i + 1:03d}", temperature=rng.uniform(16, 22), turbidity=rng.uniform(0.8, 2.5),
                  ph=rng.uniform(7.0, 7.8)) for i in range(n)]
    return boats, rng


def post(session: requests.Session, url: str, path: str, body, api_key: str) -> dict:
    headers = {"X-API-Key": api_key} if api_key else {}
    r = session.post(url.rstrip("/") + path, json=body, headers=headers, timeout=15)
    r.raise_for_status()
    return r.json()


def live(args) -> None:
    boats, rng = make_boats(args.devices, args.seed)
    s = requests.Session()
    sent = 0
    print(f"Posting a reading from {len(boats)} simulated boat(s) every {args.interval}s to {args.url}. Ctrl+C to stop.")
    while args.count == 0 or sent < args.count:
        now = datetime.now(timezone.utc)
        for b in boats:
            m = b.step(now, rng)
            out = post(s, args.url, "/api/measurements", m, args.api_key)
            flag = "  ALERT: " + "; ".join(out["alerts"]) if out["alerts"] else ""
            print(f"{m['device_id']}  T={m['temperature']}C  turbidity={m['turbidity']}NTU  pH={m['ph']}{flag}")
        sent += 1
        time.sleep(args.interval)


def backfill(args) -> None:
    boats, rng = make_boats(args.devices, args.seed)
    s = requests.Session()
    end = datetime.now(timezone.utc)
    t = end - timedelta(hours=args.backfill_hours)
    step = timedelta(minutes=args.every_minutes)
    pending: list[dict] = []
    total = alerts = 0
    while t <= end:
        pending += [b.step(t, rng) for b in boats]
        t += step
        if len(pending) >= 400 or t > end:
            out = post(s, args.url, "/api/measurements/batch", {"measurements": pending}, args.api_key)
            total += out["stored"]
            alerts += out["alerts"]
            if out["rejected"]:
                print(f"Backend rejected {len(out['rejected'])} reading(s): {out['rejected'][0]['error']}")
            pending = []
    print(f"Uploaded {total} readings ({alerts} with alerts) covering the last {args.backfill_hours} h.")


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--url", default="http://localhost:8000")
    p.add_argument("--api-key", default="", help="Only needed if the backend sets DUCKIE_API_KEY")
    p.add_argument("--devices", type=int, default=2)
    p.add_argument("--interval", type=float, default=2.0, help="Seconds between readings (live mode)")
    p.add_argument("--count", type=int, default=0, help="Stop after this many rounds (0 = run until Ctrl+C)")
    p.add_argument("--backfill-hours", type=float, default=0, help="Upload this many hours of history and exit")
    p.add_argument("--every-minutes", type=float, default=5, help="Spacing between backfilled readings")
    p.add_argument("--seed", type=int, default=7)
    args = p.parse_args()
    try:
        backfill(args) if args.backfill_hours else live(args)
    except requests.ConnectionError:
        print(f"Can't reach {args.url}. Start the backend first:  uvicorn app:app --port 8000")
    except KeyboardInterrupt:
        print("\nStopped.")


if __name__ == "__main__":
    main()
