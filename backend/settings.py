"""Runtime settings, read from environment variables so nothing secret lives in the code."""
from __future__ import annotations

import os
from dataclasses import dataclass, field


def _float(name: str, default: float) -> float:
    try:
        return float(os.environ.get(name, default))
    except ValueError:
        return default


def _bool(name: str) -> bool:
    return os.environ.get(name, "").strip().lower() in ("1", "true", "yes", "on")


@dataclass(frozen=True)
class Thresholds:
    """Alert limits. Defaults are general guide values; set your own for the water you monitor."""

    ph_min: float = field(default_factory=lambda: _float("DUCKIE_PH_MIN", 6.5))
    ph_max: float = field(default_factory=lambda: _float("DUCKIE_PH_MAX", 8.5))
    turbidity_max: float = field(default_factory=lambda: _float("DUCKIE_TURBIDITY_MAX", 5.0))
    temperature_max: float = field(default_factory=lambda: _float("DUCKIE_TEMP_MAX", 30.0))


@dataclass(frozen=True)
class Settings:
    db_path: str = field(default_factory=lambda: os.environ.get("DUCKIE_DB_PATH", "duckie.db"))
    # If set, devices must send this value in the X-API-Key header to post measurements.
    api_key: str = field(default_factory=lambda: os.environ.get("DUCKIE_API_KEY", ""))
    thresholds: Thresholds = field(default_factory=Thresholds)
    # A boat that hasn't been heard from for this long is shown as offline.
    offline_after_min: float = field(default_factory=lambda: _float("DUCKIE_OFFLINE_MIN", 10.0))
    # Where to send alerts (a Slack or Discord webhook, for example). Empty turns notifications off.
    webhook_url: str = field(default_factory=lambda: os.environ.get("DUCKIE_WEBHOOK_URL", ""), repr=False)
    alert_cooldown_min: float = field(default_factory=lambda: _float("DUCKIE_ALERT_COOLDOWN_MIN", 60.0))
    notify_simulated: bool = field(default_factory=lambda: _bool("DUCKIE_NOTIFY_SIMULATED"))


def get_settings() -> Settings:
    return Settings()
