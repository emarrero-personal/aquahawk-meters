import asyncio
import json
from datetime import datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

import aiohttp
import pytest
from aiohttp import web

from custom_components.aquahawk_meters.aquahawk_client import (
    AquaHawkClient,
    AuthenticationError,
)
from custom_components.aquahawk_meters.aquahawk_client.client import ResponseError
from custom_components.aquahawk_meters.aquahawk_client.types import (
    Interval,
    IntervalType,
    Usage,
    calendar_start,
    latest_reading,
    usage_total,
)

FIXTURES = Path(__file__).parent / "fixtures"


def fixture(name):
    return json.loads((FIXTURES / name).read_text())


@pytest.fixture
async def server(aiohttp_server, socket_enabled):
    state = {"logins": 0, "queries": [], "success": True, "status": 200}

    async def login(request):
        state["logins"] += 1
        return web.json_response({"success": state["success"]})

    async def usage(request):
        state["queries"].append(dict(request.query))
        return web.json_response(fixture("water-hour.json"), status=state["status"])

    async def meters(request):
        state["queries"].append(dict(request.query))
        data = state.get("meters", fixture("meters.json"))
        if "pages" in state:
            data = state["pages"][int(request.query["start"])]
        return web.json_response(data)

    app = web.Application()
    app.router.add_post("/login", login)
    app.router.add_get("/timeseries", usage)
    app.router.add_get("/meters", meters)
    test_server = await aiohttp_server(app)
    async with aiohttp.ClientSession() as session:
        client = AquaHawkClient(
            "ACCOUNT-01",
            f"{test_server.host}:{test_server.port}",
            "username",
            "password",
            session,
            "http",
        )
        yield client, state, session


async def test_legacy_helpers_and_shared_auth(server):
    client, state, _ = server
    usages = await asyncio.gather(
        client.get_usage_today(), client.get_usage_this_year()
    )
    assert all(isinstance(value, Usage) for value in usages)
    assert state["logins"] == 1
    assert all("meterNumber" not in query for query in state["queries"])
    assert {q["interval"] for q in state["queries"]} == {"1 day", "1 year"}


async def test_exact_query_and_meter_helpers(server):
    client, state, _ = server
    start = datetime(2026, 12, 20, tzinfo=ZoneInfo("America/New_York"))
    await client.get_usage(
        start, start + timedelta(days=1), IntervalType.ONE_HOUR, meter_number="METER-01"
    )
    query = state["queries"][0]
    assert query["interval"] == "1 hour"
    assert query["meterNumber"] == "METER-01"
    assert query["accountNumber"] == "ACCOUNT-01"
    assert query["startTime"] == "2026-12-20T00:00:00-0500"
    assert query["endTime"] == "2026-12-21T00:00:00-0500"
    assert json.loads(query["metrics"]) == {
        "waterUse": True,
        "waterUseReading": True,
        "temperature": True,
        "rainfall": True,
    }
    assert query["extraStartTime"] == query["extraEndTime"] == "true"
    await client.get_usage_today(meter_number="METER-01")
    await client.get_usage_this_year(meter_number="METER-01")
    assert all(q["meterNumber"] == "METER-01" for q in state["queries"])


async def test_authentication_failure(server):
    client, state, _ = server
    state["success"] = False
    with pytest.raises(AuthenticationError):
        await client.get_usage_today()
    assert not state["queries"]


async def test_expiry_retry_is_bounded(server):
    client, state, _ = server
    state["status"] = 401
    with pytest.raises(aiohttp.ClientResponseError):
        await client.get_usage_today()
    assert state["logins"] == 2
    assert len(state["queries"]) == 2


@pytest.mark.parametrize("status", [429, 500])
async def test_other_failures_not_retried(server, status):
    client, state, _ = server
    state["status"] = status
    with pytest.raises(aiohttp.ClientResponseError):
        await client.get_usage_today()
    assert state["logins"] == 1
    assert len(state["queries"]) == 1


async def test_borrowed_session_not_changed_or_closed(server):
    client, _, session = server
    base = session._base_url
    await client.get_usage_today()
    await client.close()
    assert session._base_url == base
    assert not session.closed


async def test_owned_session_closed():
    async with AquaHawkClient("account", "example.invalid", "user", "pass") as client:
        assert not client._session.closed
    assert client._session.closed


async def test_discovery_scoped_and_paginated(server):
    client, state, _ = server
    data = fixture("meters.json")
    district = client.hostname.split(".")[0]
    for row in data["meters"]:
        row["districtName"] = district
    full = data["meters"][:]
    state["pages"] = [{"success": True, "total": 2, "meters": [row]} for row in full]
    meters = await client.get_meters()
    del state["pages"]
    assert [m.designation for m in meters] == ["Water", "Irrigation"]
    assert meters[0].size_inches == 0.75
    assert [q["start"] for q in state["queries"]] == ["0", "1"]
    full[0]["accountNumber"] = "OTHER"
    state["meters"] = {"success": True, "total": 2, "meters": full}
    assert [m.meter_number for m in await client.get_meters()] == ["METER-02"]
    state["meters"] = {"success": True, "total": 0, "meters": []}
    assert await client.get_meters() == []
    state["meters"] = {"success": False}
    with pytest.raises(ResponseError):
        await client.get_meters()


@pytest.mark.parametrize(
    "name",
    ["account-hour", "water-hour", "irrigation-hour", "water-day", "irrigation-day"],
)
def test_live_fixtures(name):
    usage = Usage.from_dict(fixture(name + ".json"))
    assert usage.timeseries
    expected = IntervalType.ONE_DAY if name.endswith("day") else IntervalType.ONE_HOUR
    assert all(isinstance(row, Interval) for row in usage.timeseries)
    assert all(row.interval is expected for row in usage.timeseries)
    assert json.loads(usage.timeseries[0].to_json())["interval"] == expected.value
    reading = latest_reading(usage)
    if name.endswith("day") or name.startswith("account"):
        assert reading is None
    else:
        assert reading.gallons > 0
        assert reading.timestamp.tzinfo is not None
        assert usage.timeseries[-1].water_use is None


def test_legacy_fixture():
    usage = Usage.from_json((Path(__file__).parent / "test_usage.json").read_text())
    assert usage.timeseries[10].water_use.gallons == 3.36623
    assert latest_reading(usage) is None


def test_newest_valid_reading_and_zero():
    usage = Usage.from_dict(fixture("water-hour.json"))
    row = next(row for row in usage.timeseries if row.water_use_reading)
    row.water_use_reading["gallons"] = 0
    usage.timeseries.reverse()
    assert latest_reading(usage).gallons == 0
    row.water_use_reading = {"num": 2, "gallons": 123}
    assert latest_reading(usage) is None
    row.water_use_reading = "unexpected"
    assert latest_reading(usage) is None


def test_window_boundaries_missing_and_duplicates():
    usage = Usage.from_dict(fixture("water-day.json"))
    start = usage.timeseries[1].start_time
    end = usage.timeseries[1].end_time
    assert usage_total(usage, start, end) == 72
    assert usage_total(usage, start, end - timedelta(hours=1)) is None
    assert usage_total(usage, start, end - timedelta(hours=1), partial_end=True) == 72
    usage.timeseries.append(usage.timeseries[1])
    assert usage_total(usage, start, end) == 72
    usage.timeseries[1].water_use.gallons = 0
    assert usage_total(usage, start, end) == 0
    usage.timeseries[1].water_use = None
    assert usage_total(usage, start, end) is None
    usage.timeseries = []
    assert usage_total(usage, start, end) is None


@pytest.mark.parametrize(
    "day,hours", [(datetime(2026, 3, 8, 12), 23), (datetime(2026, 11, 1, 12), 25)]
)
def test_dst_calendar_boundaries(day, hours):
    now = day.replace(tzinfo=ZoneInfo("America/New_York"))
    start = calendar_start(now, "day")
    end = start + timedelta(days=1)
    assert (
        end.astimezone(timezone.utc) - start.astimezone(timezone.utc)
    ).total_seconds() == hours * 3600
    assert calendar_start(now, "year").month == 1
    assert calendar_start(now, "month").day == 1


async def test_incorrect_old_login_mock_is_rejected(server):
    client, _, _ = server
    from unittest.mock import AsyncMock

    client.http_post_request = AsyncMock(return_value={"authenticated": True})
    with pytest.raises(AuthenticationError):
        await client.authenticate()


async def test_invalid_json_and_failed_usage(server):
    from unittest.mock import AsyncMock

    client, _, _ = server
    client.http_get_request = AsyncMock(return_value="not json")
    with pytest.raises(json.JSONDecodeError):
        await client.get_usage_today()
    client.http_get_request = AsyncMock(return_value='{"success": false}')
    with pytest.raises(ResponseError):
        await client.get_usage_today()


async def test_expired_session_recovers(server):
    from unittest.mock import AsyncMock

    client, state, _ = server
    client.http_get_request = AsyncMock(
        side_effect=[
            aiohttp.ClientResponseError(None, (), status=401),
            json.dumps(fixture("water-hour.json")),
        ]
    )
    assert isinstance(await client.get_usage_today(), Usage)
    assert state["logins"] == 2


async def test_window_rejects_naive_boundaries(server):
    client, state, _ = server
    with pytest.raises(ValueError):
        await client.get_usage_window(datetime(2026, 1, 1), datetime(2026, 1, 2))
    assert state["logins"] == 0


def test_reading_bad_time_shape_and_fractional_rainfall():
    data = fixture("irrigation-hour.json")
    row = next(row for row in data["timeseries"] if row.get("waterUseReading"))
    row["timestamp"] = "invalid"
    assert latest_reading(Usage.from_dict(data)) is None
    row["timestamp"] = "2026-12-21T12:00:00Z"
    row["waterUseReading"] = {"num": 1, "gallons": None}
    assert latest_reading(Usage.from_dict(data)) is None
    from custom_components.aquahawk_meters.aquahawk_client.types import Rainfall

    rainfall = Rainfall.from_dict(
        {
            "num": 1,
            "min": 0.25,
            "max": 0.25,
            "sum": 0.25,
            "sumSq": 0.0625,
            "sumIx": 0.25,
            "inches": 0.25,
            "centimeters": 0.635,
            "millimeters": 6.35,
        }
    )
    assert rainfall.inches == 0.25


def test_window_gap_conflict_and_extra_end():
    from copy import deepcopy

    usage = Usage.from_dict(fixture("water-day.json"))
    start, end = usage.timeseries[0].start_time, usage.timeseries[-1].end_time
    usage.timeseries.pop(1)
    assert usage_total(usage, start, end) is None
    usage = Usage.from_dict(fixture("water-day.json"))
    duplicate = deepcopy(usage.timeseries[0])
    duplicate.water_use.gallons = 999
    usage.timeseries.append(duplicate)
    assert usage_total(usage, start, end) is None


def test_optional_meter_metadata_and_partial_metrics():
    from custom_components.aquahawk_meters.aquahawk_client.types import (
        Meter,
        Rainfall,
        WaterUsage,
    )

    meter = Meter.from_dict(
        {"meterNumber": "ONE", "attributes": None, "meterDescription": None}
    )
    assert meter.designation is None
    assert meter.size_inches is None
    assert meter.radio_number is None
    assert Rainfall.from_dict({"inches": 0.25}).inches == 0.25
    assert WaterUsage.from_dict({"gallons": 0}).gallons == 0
    assert WaterUsage.from_dict({}).gallons is None


def test_conflicting_reading_duplicates():
    from copy import deepcopy

    usage = Usage.from_dict(fixture("water-hour.json"))
    reading_row = next(row for row in usage.timeseries if row.water_use_reading)
    duplicate = deepcopy(reading_row)
    duplicate.water_use_reading["gallons"] += 1
    usage.timeseries.append(duplicate)
    assert latest_reading(usage) is None


@pytest.mark.parametrize("shape", ["unexpected", [], 5, {"gallons": 123}])
def test_unexpected_live_reading_shape(shape):
    data = fixture("water-hour.json")
    row = next(row for row in data["timeseries"] if row.get("waterUseReading"))
    row["waterUseReading"] = shape
    assert latest_reading(Usage.from_dict(data)) is None


async def test_data_response_callback_excludes_login_and_tracks_errors(server):
    from unittest.mock import AsyncMock

    client, state, _ = server
    client.on_response = AsyncMock()
    await client.authenticate()
    client.on_response.assert_not_awaited()
    await client.get_usage_today()
    client.on_response.assert_awaited_once_with(fixture("water-hour.json"))
    await client.get_meters()
    assert client.on_response.await_args.args[0] == fixture("meters.json")
    state["meters"] = {"success": False, "message": "query failed"}
    with pytest.raises(ResponseError):
        await client.get_meters()
    assert client.on_response.await_args.args[0] == state["meters"]
    count = client.on_response.await_count
    state["status"] = 503
    with pytest.raises(aiohttp.ClientResponseError):
        await client.get_usage_today()
    assert client.on_response.await_count == count
