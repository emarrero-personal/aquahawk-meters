from datetime import datetime
from zoneinfo import ZoneInfo

import pytest

from custom_components.aquahawk_meters.coordinator import billing_period_start


@pytest.mark.parametrize(
    ("observation", "day", "expected"),
    [
        ((2026, 12, 21), 25, (2026, 11, 25)),
        ((2026, 12, 25), 25, (2026, 12, 25)),
        ((2027, 1, 2), 25, (2026, 12, 25)),
        ((2027, 2, 28), 31, (2027, 2, 28)),
        ((2028, 2, 28), 31, (2028, 1, 31)),
        ((2028, 2, 29), 31, (2028, 2, 29)),
    ],
)
def test_billing_boundary(observation, day, expected):
    zone = ZoneInfo("America/New_York")
    assert billing_period_start(
        datetime(*observation, 7, tzinfo=zone), day
    ) == datetime(*expected, tzinfo=zone)


def test_invalid_billing_boundary():
    with pytest.raises(ValueError):
        billing_period_start(datetime(2026, 12, 21), 0)
