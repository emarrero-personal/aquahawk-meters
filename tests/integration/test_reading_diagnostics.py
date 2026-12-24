from datetime import datetime, timedelta, timezone

import pytest

from custom_components.aquahawk_meters.aquahawk_client.types import MeterReading
from custom_components.aquahawk_meters.coordinator import reading_diagnostics


@pytest.mark.parametrize(
    ("hours", "status"), [(0, "fresh"), (48, "fresh"), (49, "stale"), (74, "stale")]
)
def test_reading_age_and_staleness(hours, status):
    now = datetime(2026, 12, 24, tzinfo=timezone.utc)
    reading = MeterReading(100, now - timedelta(hours=hours))
    assert reading_diagnostics(reading, now) == {
        "reading_age_hours": hours,
        "reading_status": status,
    }


def test_no_reading_and_future_reading_have_no_age():
    now = datetime(2026, 12, 24, tzinfo=timezone.utc)
    for reading in (None, MeterReading(100, now + timedelta(hours=1))):
        assert reading_diagnostics(reading, now) == {
            "reading_age_hours": None,
            "reading_status": "no_reading",
        }
