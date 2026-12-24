"""Define package types."""

import math
import re
from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum
from typing import List, Optional

import dataclasses_json.cfg
from dataclasses_json import LetterCase, config

dataclasses_json.cfg.global_config.encoders[datetime] = datetime.isoformat
dataclasses_json.cfg.global_config.decoders[datetime] = datetime.fromisoformat


class IntervalType(Enum):
    """Supported aggregation periods in the AquaHawk API."""

    ONE_HOUR = "1 hour"
    ONE_DAY = "1 day"
    ONE_MONTH = "1 month"
    ONE_YEAR = "1 year"


@dataclass
class WaterUsage(dataclasses_json.DataClassJsonMixin):
    dataclass_json_config = config(letter_case=LetterCase.CAMEL)["dataclasses_json"]
    num: Optional[float] = None
    min: Optional[float] = None
    max: Optional[float] = None
    sum: Optional[float] = None
    sumSq: Optional[float] = None
    sumIx: Optional[float] = None
    gallons: Optional[float] = None
    thousandGallons: Optional[float] = field(
        default=None, metadata=config(field_name="thousand gallons")
    )
    hundredGallons: Optional[float] = field(
        default=None, metadata=config(field_name="hundred gallons")
    )
    cubicMeters: Optional[float] = field(
        default=None, metadata=config(field_name="cubic meters")
    )
    liters: Optional[float] = None
    thousandCubicFeet: Optional[float] = field(
        default=None, metadata=config(field_name="thousand cubic feet")
    )
    hundredCubicFeet: Optional[float] = field(
        default=None, metadata=config(field_name="hundred cubic feet")
    )
    cubicFeet: Optional[float] = field(
        default=None, metadata=config(field_name="cubic feet")
    )
    acreInches: Optional[float] = field(
        default=None, metadata=config(field_name="acre inches")
    )
    acreFeet: Optional[float] = field(
        default=None, metadata=config(field_name="acre feet")
    )


@dataclass
class Rainfall(dataclasses_json.DataClassJsonMixin):
    dataclass_json_config = config(letter_case=LetterCase.CAMEL)["dataclasses_json"]
    num: Optional[float] = None
    min: Optional[float] = None
    max: Optional[float] = None
    sum: Optional[float] = None
    sum_sq: Optional[float] = None
    sum_ix: Optional[float] = None
    inches: Optional[float] = None
    centimeters: Optional[float] = None
    millimeters: Optional[float] = None


@dataclass
class Temperature(dataclasses_json.DataClassJsonMixin):
    dataclass_json_config = config(letter_case=LetterCase.CAMEL)["dataclasses_json"]
    num: Optional[int] = None
    min: Optional[float] = None
    max: Optional[float] = None
    sum: Optional[float] = None
    sum_sq: Optional[float] = None
    sum_ix: Optional[float] = None
    sum_pos: Optional[float] = 0.0
    degrees: Optional[float] = 0.0
    fahrenheit: Optional[float] = 0.0
    celsius: Optional[float] = 0.0


@dataclass
class Interval(dataclasses_json.DataClassJsonMixin):
    """Measurements for one reported time interval."""

    dataclass_json_config = config(letter_case=LetterCase.CAMEL)["dataclasses_json"]
    interval: IntervalType
    timezone: str
    timestamp: str
    start_time: datetime
    end_time: datetime
    msec: int
    water_use_actual: Optional[WaterUsage] = None
    water_use: Optional[WaterUsage] = None
    rainfall: Optional[Rainfall] = None
    high_temp: Optional[Temperature] = None
    low_temp: Optional[Temperature] = None
    avg_temp: Optional[Temperature] = None
    water_use_reading: Optional[dict] = field(
        default=None,
        metadata=config(
            decoder=lambda value: value if isinstance(value, dict) else None
        ),
    )


@dataclass
class Usage(dataclasses_json.DataClassJsonMixin):
    dataclass_json_config = config(letter_case=LetterCase.CAMEL)["dataclasses_json"]
    success: bool
    message: str
    total: int
    timeseries: List[Interval]
    first_time: Optional[datetime] = None
    last_time: Optional[datetime] = None


def valid_number(value):
    """Accept finite JSON numbers, including zero, without coercing missing values."""
    return (
        isinstance(value, (int, float))
        and not isinstance(value, bool)
        and math.isfinite(value)
    )


@dataclass(frozen=True)
class Meter:
    """Account-scoped metadata from the observed /meters contract."""

    meter_number: str
    designation: Optional[str] = None
    radio_number: Optional[str] = None
    size_inches: Optional[float] = None

    @classmethod
    def from_dict(cls, data):
        number = data.get("meterNumber")
        if not isinstance(number, str) or not number:
            raise ValueError("Missing or invalid meter number")
        attributes = data.get("attributes")
        if not isinstance(attributes, dict):
            attributes = {}
        description = data.get("meterDescription")
        if not isinstance(description, str):
            description = ""
        size = re.match(r"^(\d*\.?\d+)\s+in\b", description)
        return cls(
            number,
            attributes.get("Meter Function")
            if isinstance(attributes.get("Meter Function"), str)
            else None,
            data.get("radioNumber")
            if isinstance(data.get("radioNumber"), str)
            else None,
            float(size[1]) if size else None,
        )


@dataclass(frozen=True)
class MeterReading:
    gallons: float
    timestamp: datetime


def latest_reading(usage: Usage) -> Optional[MeterReading]:
    """Use a single physical reading from an hourly bucket, never its sum.

    The timestamp identifies the provider's hourly observation bucket; it is
    not a claimed sub-hour measurement time. Aggregated readings are rejected.
    """
    readings = {}
    for row in usage.timeseries:
        data = row.water_use_reading
        if row.interval != IntervalType.ONE_HOUR or not isinstance(data, dict):
            continue
        value = data.get("gallons")
        if (
            type(data.get("num")) is not int
            or data["num"] != 1
            or not valid_number(value)
            or value < 0
        ):
            continue
        try:
            timestamp = datetime.fromisoformat(row.timestamp.replace("Z", "+00:00"))
        except (ValueError, AttributeError):
            continue
        if timestamp.tzinfo is not None:
            reading = MeterReading(value, timestamp)
            if timestamp in readings and readings[timestamp] != reading:
                readings[timestamp] = None
            elif timestamp not in readings:
                readings[timestamp] = reading
    return readings[max(readings)] if readings else None


def usage_total(
    usage: Usage, start: datetime, end: datetime, *, partial_end=False
) -> Optional[float]:
    """Sum unique buckets inside an aligned window, excluding boundary extras.

    Calendar-to-date windows can include the provider's partial final bucket.
    Missing buckets make the total unknown. No observations means unknown.
    """
    if start.tzinfo is None or end.tzinfo is None or end <= start:
        raise ValueError("A positive timezone-aware window is required")
    buckets = {}
    for row in usage.timeseries:
        if row.start_time.tzinfo is None or row.end_time.tzinfo is None:
            continue
        if row.start_time < start or row.start_time >= end:
            continue
        if row.end_time > end and not partial_end:
            continue
        key = (row.start_time, row.end_time)
        value = row.water_use.gallons if row.water_use else None
        if key in buckets and buckets[key] != value:
            return None  # conflicting duplicate observations
        buckets[key] = value
    if not buckets or any(not valid_number(value) for value in buckets.values()):
        return None
    ordered = sorted(buckets)
    if ordered[0][0] != start or ordered[-1][1] < end:
        return None
    if any(left[1] != right[0] for left, right in zip(ordered, ordered[1:])):
        return None
    return sum(buckets.values())


def calendar_start(now: datetime, period: str) -> datetime:
    """Return the local calendar boundary, preserving DST-aware timezone rules."""
    if now.tzinfo is None:
        raise ValueError("A timezone-aware datetime is required")
    if period not in ("day", "month", "year"):
        raise ValueError("Expected day, month or year")
    return now.replace(
        month=1 if period == "year" else now.month,
        day=1 if period in ("month", "year") else now.day,
        hour=0,
        minute=0,
        second=0,
        microsecond=0,
    )
