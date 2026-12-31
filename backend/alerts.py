"""Turn a reading into a list of human-readable alerts using the configured thresholds."""
from __future__ import annotations

from typing import Optional

from settings import Thresholds


def check(temperature: Optional[float], turbidity: Optional[float], ph: Optional[float], t: Thresholds) -> list[str]:
    """A missing value (None) means that sensor failed; the others are still checked."""
    alerts = []
    if ph is not None and ph < t.ph_min:
        alerts.append(f"pH {ph:.2f} below {t.ph_min}")
    if ph is not None and ph > t.ph_max:
        alerts.append(f"pH {ph:.2f} above {t.ph_max}")
    if turbidity is not None and turbidity > t.turbidity_max:
        alerts.append(f"turbidity {turbidity:.1f} NTU above {t.turbidity_max}")
    if temperature is not None and temperature > t.temperature_max:
        alerts.append(f"temperature {temperature:.1f} C above {t.temperature_max}")
    return alerts
