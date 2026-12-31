"""Terminal dashboard for Duckie: latest readings, per-device summary and alerts.

    python dashboard.py                 # latest 10 readings from every device
    python dashboard.py --device duckie-sim-001 --limit 20
    python dashboard.py --watch 5       # refresh every 5 seconds
    python dashboard.py --summary       # one line per device with min / mean / max

The web dashboard at http://localhost:8000 shows the same data as charts.
"""
from __future__ import annotations

import argparse
import os
import sys
import time
from datetime import datetime

import requests

RED, DIM, RESET = ("\033[31m", "\033[2m", "\033[0m") if sys.stdout.isatty() else ("", "", "")
if os.name == "nt":
    os.system("")  # turn on colour codes in the Windows console


def fetch(url: str, path: str, **params):
    r = requests.get(url.rstrip("/") + path, params={k: v for k, v in params.items() if v is not None}, timeout=10)
    r.raise_for_status()
    return r.json()


def fmt_time(ts: str) -> str:
    return datetime.fromisoformat(ts.replace("Z", "+00:00")).astimezone().strftime("%Y-%m-%d %H:%M:%S")


def num(v: float | None, spec: str) -> str:
    """Format a value, or show a dash when that sensor sent nothing."""
    width = int(spec.split(".")[0])
    return f"{'-':>{width}}" if v is None else f"{v:>{spec}f}"


def show_latest(url: str, device: str | None, limit: int) -> None:
    rows = fetch(url, "/api/measurements", device_id=device, limit=limit)
    if not rows:
        print("No measurements yet. Start a Duckie or run:  python simulate.py")
        return
    print(f"Latest {len(rows)} reading(s), newest first:\n")
    for m in rows:
        line = (f"[{fmt_time(m['timestamp'])}] {m['device_id']:<18} T={num(m['temperature'], '5.1')}C  "
                f"turbidity={num(m['turbidity'], '6.1')} NTU  pH={num(m['ph'], '5.2')}"
                + ("  (simulated)" if m["source"] == "simulated" else ""))
        if m["alerts"]:
            line = f"{RED}{line}  ! {'; '.join(m['alerts'])}{RESET}"
        print(line)


def show_summary(url: str) -> None:
    devices = fetch(url, "/api/devices")
    if not devices:
        print("No devices have reported yet.")
        return
    print(f"{'device':<18} {'readings':>8}  {'temperature C':>20}  {'turbidity NTU':>20}  {'pH':>17}  alerts  status   last seen")
    for d in devices:
        s = fetch(url, "/api/stats", device_id=d["device_id"])

        def rng(k: str) -> str:
            if s[k] is None:
                return "-"
            return f"{s[k]['min']:.1f}/{s[k]['mean']:.1f}/{s[k]['max']:.1f}"

        print(f"{d['device_id']:<18} {d['measurements']:>8}  {rng('temperature'):>20}  {rng('turbidity'):>20}  "
              f"{rng('ph'):>17}  {s['alert_count']:>6}  {d['status']:<7}  {fmt_time(d['last_seen'])}")
    print(f"{DIM}(min/mean/max){RESET}")


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--url", default=os.environ.get("DUCKIE_URL", "http://localhost:8000"))
    p.add_argument("--device")
    p.add_argument("--limit", type=int, default=10)
    p.add_argument("--summary", action="store_true")
    p.add_argument("--watch", type=float, default=0, help="Refresh every N seconds")
    args = p.parse_args()
    try:
        while True:
            if args.watch:
                print("\033[2J\033[H", end="")
            show_summary(args.url) if args.summary else show_latest(args.url, args.device, args.limit)
            if not args.watch:
                break
            time.sleep(args.watch)
    except requests.ConnectionError:
        print(f"Can't reach the backend at {args.url}. Start it with:  uvicorn app:app --port 8000")
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
