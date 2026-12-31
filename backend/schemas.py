"""Request and response models. Validation here keeps bad sensor readings out of the database."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any, Literal, Optional

from pydantic import BaseModel, Field, field_validator, model_validator

DEVICE_ID_PATTERN = r"^[A-Za-z0-9_.-]{1,64}$"
# Where a reading came from. "unknown" is for devices that don't say, and for data stored before this existed.
Source = Literal["sensor", "simulated", "unknown"]


class MeasurementIn(BaseModel):
    device_id: str = Field(pattern=DEVICE_ID_PATTERN, examples=["duckie-esp32-001"])
    # Leave a value out (or send null) when its sensor has failed; the working sensors' values are still kept.
    temperature: Optional[float] = Field(default=None, ge=-5, le=60, description="Water temperature in degrees C")
    turbidity: Optional[float] = Field(default=None, ge=0, le=4000, description="Turbidity in NTU")
    ph: Optional[float] = Field(default=None, ge=0, le=14)
    source: Source = Field(default="unknown", description="'sensor' for real water, 'simulated' for test data")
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

    @model_validator(mode="after")
    def _has_a_value(self) -> "MeasurementIn":
        if self.temperature is None and self.turbidity is None and self.ph is None:
            raise ValueError("send at least one of temperature, turbidity or ph")
        return self


class Measurement(BaseModel):
    id: int
    device_id: str
    temperature: Optional[float]
    turbidity: Optional[float]
    ph: Optional[float]
    source: Source
    timestamp: datetime
    received_at: datetime
    battery_v: Optional[float] = None
    lat: Optional[float] = None
    lon: Optional[float] = None
    alerts: list[str] = []


class BatchIn(BaseModel):
    # Checked one by one in the endpoint, so a single bad reading doesn't cost the whole batch.
    measurements: list[Any] = Field(min_length=1, max_length=500, description="Same fields as POST /api/measurements")


class Rejected(BaseModel):
    index: int
    error: str


class BatchOut(BaseModel):
    stored: int
    duplicates: int
    alerts: int
    rejected: list[Rejected]


class Device(BaseModel):
    device_id: str
    measurements: int
    first_seen: datetime
    last_seen: datetime
    last_received: datetime
    status: Literal["online", "offline"]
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
