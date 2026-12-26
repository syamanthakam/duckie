"""Request and response models. Validation here keeps bad sensor readings out of the database."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Optional

from pydantic import BaseModel, Field, field_validator

DEVICE_ID_PATTERN = r"^[A-Za-z0-9_.-]{1,64}$"


class MeasurementIn(BaseModel):
    device_id: str = Field(pattern=DEVICE_ID_PATTERN, examples=["duckie-esp32-001"])
    temperature: float = Field(ge=-5, le=60, description="Water temperature in degrees C")
    turbidity: float = Field(ge=0, le=4000, description="Turbidity in NTU")
    ph: float = Field(ge=0, le=14)
    timestamp: Optional[datetime] = Field(
        default=None, description="When the reading was taken (UTC). Omit to use the time it arrives."
    )
    battery_v: Optional[float] = Field(default=None, ge=0, le=30)
    lat: Optional[float] = Field(default=None, ge=-90, le=90)
    lon: Optional[float] = Field(default=None, ge=-180, le=180)

    @field_validator("timestamp")
    @classmethod
    def _utc_and_not_future(cls, v: Optional[datetime]) -> Optional[datetime]:
        if v is None:
            return None
        if v.tzinfo is None:
            v = v.replace(tzinfo=timezone.utc)
        v = v.astimezone(timezone.utc)
        if v > datetime.now(timezone.utc) + timedelta(minutes=5):
            raise ValueError("timestamp is in the future; check the device clock")
        return v


class Measurement(BaseModel):
    id: int
    device_id: str
    temperature: float
    turbidity: float
    ph: float
    timestamp: datetime
    received_at: datetime
    battery_v: Optional[float] = None
    lat: Optional[float] = None
    lon: Optional[float] = None
    alerts: list[str] = []


class BatchIn(BaseModel):
    measurements: list[MeasurementIn] = Field(min_length=1, max_length=500)


class BatchOut(BaseModel):
    stored: int
    alerts: int


class Device(BaseModel):
    device_id: str
    measurements: int
    first_seen: datetime
    last_seen: datetime
    latest: Measurement


class MetricStats(BaseModel):
    min: float
    max: float
    mean: float


class Stats(BaseModel):
    device_id: Optional[str]
    count: int
    since: Optional[datetime]
    temperature: Optional[MetricStats]
    turbidity: Optional[MetricStats]
    ph: Optional[MetricStats]
    alert_count: int
