"""Turn a reading into a list of human-readable alerts using the configured thresholds."""
from __future__ import annotations

from settings import Thresholds


def check(temperature: float, turbidity: float, ph: float, t: Thresholds) -> list[str]:
    alerts = []
    if ph < t.ph_min:
        alerts.append(f"pH {ph:.2f} below {t.ph_min}")
    if ph > t.ph_max:
        alerts.append(f"pH {ph:.2f} above {t.ph_max}")
    if turbidity > t.turbidity_max:
        alerts.append(f"turbidity {turbidity:.1f} NTU above {t.turbidity_max}")
    if temperature > t.temperature_max:
        alerts.append(f"temperature {temperature:.1f} C above {t.temperature_max}")
    return alerts
