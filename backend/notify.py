"""Push alerts to a webhook (Slack, Discord, or anything that accepts JSON).

Set DUCKIE_WEBHOOK_URL to turn this on. Repeats of the same alert are held back for DUCKIE_ALERT_COOLDOWN_MIN,
so a boat sitting in murky water sends one message instead of one every 30 seconds.
"""
from __future__ import annotations

import logging
import threading
from datetime import datetime, timedelta, timezone
from typing import Callable, Optional

import requests

from settings import Settings

log = logging.getLogger("duckie.notify")
MAX_AGE = timedelta(hours=1)  # older readings (uploaded after a long time offline) are stored but not announced


def post_webhook(url: str, text: str) -> None:
    # Slack reads "text" and Discord reads "content"; each ignores the other.
    requests.post(url, json={"text": text, "content": text}, timeout=10).raise_for_status()


class Notifier:
    def __init__(self, settings: Settings, send: Callable[[str, str], None] = post_webhook):
        self.settings = settings
        self._send = send
        self._lock = threading.Lock()
        self._last_sent: dict[tuple[str, str], datetime] = {}
        self._offline: Optional[set[str]] = None  # None until the first check

    @property
    def enabled(self) -> bool:
        return bool(self.settings.webhook_url)

    def _deliver(self, text: str) -> bool:
        try:
            self._send(self.settings.webhook_url, text)
            return True
        except requests.RequestException as e:
            # The URL is a secret and requests puts it in its messages, so log only the kind of error.
            log.warning("Couldn't deliver a notification (%s)", type(e).__name__)
            return False

    def readings(self, rows: list[dict], now: Optional[datetime] = None) -> int:
        """Announce new alerts in freshly stored readings. Returns the number of messages delivered."""
        if not self.enabled:
            return 0
        now = now or datetime.now(timezone.utc)
        cooldown = timedelta(minutes=self.settings.alert_cooldown_min)
        latest: dict[tuple[str, str], str] = {}
        for r in rows:
            if r["source"] == "simulated" and not self.settings.notify_simulated:
                continue
            if now - r["timestamp"] > MAX_AGE:
                continue
            for a in r["alerts"]:
                kind = a.split()[0] + (" below" if " below " in a else " above")
                latest[(r["device_id"], kind)] = a
        sent = 0
        for key, text in latest.items():
            with self._lock:
                before = self._last_sent.get(key)
                if before and now - before < cooldown:
                    continue
                self._last_sent[key] = now
            if self._deliver(f"Duckie {key[0]}: {text}"):
                sent += 1
            else:
                with self._lock:  # not delivered, so the next reading may try again
                    self._last_sent.pop(key, None)
        return sent

    def offline(self, devices: list[dict]) -> int:
        """Announce boats that went quiet or came back since the last check."""
        if not self.enabled:
            return 0
        watched = {d["device_id"]: d for d in devices
                   if d["latest"]["source"] != "simulated" or self.settings.notify_simulated}
        now_offline = {i for i, d in watched.items() if d["status"] == "offline"}
        if self._offline is None:  # just started: don't announce boats that were already off
            self._offline = now_offline
            return 0
        sent = 0
        for i in sorted(now_offline - self._offline):
            if self._deliver(f"Duckie {i}: no data for over {self.settings.offline_after_min:g} minutes"):
                self._offline.add(i)
                sent += 1
        for i in sorted(self._offline - now_offline):
            if i not in watched or self._deliver(f"Duckie {i}: back online"):
                self._offline.discard(i)
                sent += i in watched
        return sent
