# aquahawk_client

Async Python client for AquaHawk (Python 3.11+).

```python
from datetime import datetime, timedelta, timezone
from custom_components.aquahawk_meters.aquahawk_client import AquaHawkClient
from custom_components.aquahawk_meters.aquahawk_client.types import IntervalType, latest_reading, usage_total

async with AquaHawkClient(account, hostname, username, password) as client:
    meters = await client.get_meters()
    end = datetime.now(timezone.utc).replace(minute=0, second=0, microsecond=0)
    start = end - timedelta(hours=24)
    for meter in meters:
        usage = await client.get_usage_window(
            start - timedelta(hours=24), end, IntervalType.ONE_HOUR,
            meter_number=meter.meter_number,
        )
        reading = latest_reading(usage)
        gallons = usage_total(usage, start, end)
```

`IntervalType` is the enum of supported aggregation periods (`ONE_HOUR`,
`ONE_DAY`, `ONE_MONTH`, `ONE_YEAR`). Each `Interval` dataclass represents one
reported time interval; `Usage.timeseries` contains a list of these records.
Python callers should import `IntervalType` instead of the former `Interval`
enum, and `Interval` instead of the former `Timesery` dataclass. The AquaHawk
JSON field `interval` and its string values are unchanged.

`get_usage(startTime, endTime, interval)` preserves positional callers and its
`Usage` result. Omit the keyword-only `meter_number` for account aggregates.
`get_usage_today()` retains its historical rolling-day request with daily
buckets; it does **not** mean a calendar day. `get_usage_this_year()` also keeps
its legacy request boundaries. Both accept `meter_number` as a keyword.

For new calendar metrics, use `calendar_start(now, "day" | "month" | "year")`
with an aware datetime in the provider's time-series timezone. Pass explicit
boundaries to `get_usage_window`. For rolling 24 hours across DST, subtract
24 hours in UTC. `usage_total` excludes extra boundary rows, deduplicates
identical buckets, and returns `None` for missing coverage, null data or
conflicting duplicates. Its `partial_end=True` option accepts a calendar's
partial final bucket; use it only for calendar-to-date windows. Zero remains
valid. No billing-cycle semantics are implied.

`waterUse` can contain provider estimates/backfilled averages. It is distinct
from `waterUseActual`, which the sampled API attached only to the physical
observation bucket. Do not interpret either field as an interchangeable
lifetime counter. `latest_reading` accepts `waterUseReading.gallons` only from
an hourly bucket with exactly one reading, preserves fractional gallons, and
returns the newest valid reading and the provider bucket timestamp. It never
sums cumulative readings or substitutes consumption for a physical reading.
The timestamp has hourly resolution; it does not assert a sub-hour measurement
time. Readings outside the requested history window cannot be recovered by
this helper.

Clients authenticate once, serialize concurrent login attempts, and retry a
401/403 GET once after logging in again. Other failures (including rate limits)
are surfaced without automatic retries. API `success: false` raises
`ResponseError`. Owned sessions have a 30-second timeout and are closed by the
async context manager or `close()`. A supplied session remains caller-owned;
its URL configuration and lifetime are untouched. Use a separate cookie jar
per utility account.

Meter discovery checks account/district membership and follows offset pages,
with a 100-page safety limit. Stable meter numbers identify meters; optional
portal designations, radio numbers and sizes are metadata. Unknown fields are
ignored. Missing readings remain unknown.

## Development

The client lives inside the integration and uses the root development environment
and test configuration. See the [repository instructions](../README.md).

The live read-only contract and fixture provenance are documented in
[API_CONTRACT.md](API_CONTRACT.md). No package publication is implied.
