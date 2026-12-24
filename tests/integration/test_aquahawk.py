from datetime import datetime, timedelta, timezone
from unittest.mock import AsyncMock, Mock, patch
from zoneinfo import ZoneInfo

import aiohttp
import pytest
from homeassistant import config_entries
from homeassistant.const import STATE_UNAVAILABLE
from homeassistant.exceptions import ConfigEntryAuthFailed
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.update_coordinator import UpdateFailed
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.aquahawk_meters import async_setup_entry
from custom_components.aquahawk_meters.aquahawk_client import AuthenticationError
from custom_components.aquahawk_meters.aquahawk_client.types import (
    Interval,
    IntervalType,
    Meter,
    Usage,
    WaterUsage,
    calendar_start,
)
from custom_components.aquahawk_meters.config_flow import validate_auth
from custom_components.aquahawk_meters.const import DOMAIN, Period
from custom_components.aquahawk_meters.coordinator import (
    AccountData,
    AquaHawkCoordinator,
)
from custom_components.aquahawk_meters.sensor import (
    DESCRIPTIONS,
    AquaHawkMeterSensor,
)

CONFIG = {
    "hostname": "example.aquahawk.us",
    "account_number": "ACCOUNT-01",
    "username": "user",
    "password": "pass",
}


@pytest.fixture(autouse=True)
def custom(enable_custom_integrations):
    pass


@pytest.fixture
def client():
    client = Mock()
    client.account_number = "ACCOUNT-01"
    client.hostname = "example.aquahawk.us"
    client.authenticate = AsyncMock()
    client.close = AsyncMock()
    client.get_meters = AsyncMock(
        return_value=[Meter("METER-01", "Water"), Meter("METER-02", "Irrigation")]
    )
    client.get_usage_today = AsyncMock(return_value=Usage(True, "success", 0, []))
    client.get_usage_window = AsyncMock(return_value=Usage(True, "success", 0, []))
    client.get_usage_this_year = AsyncMock(return_value=Usage(True, "success", 0, []))
    return client


@pytest.fixture
def values():
    return {
        "reading": 12345.5,
        "reading_time": datetime(2026, 12, 21, 12, tzinfo=timezone.utc),
        "daily": 12,
        "last_24_hours": 100,
        "monthly": 200,
        "yearly": 300,
    }


async def test_validate_auth_awaits_and_closes(hass, client):
    with patch(
        "custom_components.aquahawk_meters.config_flow.AquaHawkClient",
        return_value=client,
    ):
        await validate_auth(hass=hass, **CONFIG)
        client.authenticate.assert_awaited_once()
        # Validation detaches its temporary session on success and failure.
        client.authenticate.side_effect = AuthenticationError()
        with pytest.raises(AuthenticationError):
            await validate_auth(hass=hass, **CONFIG)


async def test_connection_diagnostics_exclude_sensitive_details(hass, client, caplog):
    client.authenticate.side_effect = aiohttp.ClientResponseError(
        None, (), status=503, message="sensitive-response-detail"
    )
    with patch(
        "custom_components.aquahawk_meters.config_flow.AquaHawkClient",
        return_value=client,
    ):
        with pytest.raises(aiohttp.ClientResponseError):
            await validate_auth(hass=hass, **CONFIG)
    assert "ClientResponseError (HTTP status: 503)" in caplog.text
    assert "sensitive-response-detail" not in caplog.text


@pytest.mark.parametrize(
    "failure,error",
    [
        (AuthenticationError(), "auth"),
        (aiohttp.ClientConnectionError(), "cannot_connect"),
    ],
)
async def test_config_failure_returns_form(hass, failure, error):
    with patch(
        "custom_components.aquahawk_meters.config_flow.validate_auth",
        side_effect=failure,
    ):
        result = await hass.config_entries.flow.async_init(
            DOMAIN, context={"source": config_entries.SOURCE_USER}, data=CONFIG
        )
    assert result["type"] == "form"
    assert result["errors"] == {"base": error}
    assert not hass.config_entries.async_entries(DOMAIN)


async def test_config_success(hass):
    legacy = MockConfigEntry(domain="aquahawk", data=CONFIG)
    legacy.add_to_hass(hass)
    with (
        patch(
            "custom_components.aquahawk_meters.config_flow.validate_auth",
            new=AsyncMock(),
        ),
        patch("custom_components.aquahawk_meters.async_setup_entry", return_value=True),
    ):
        result = await hass.config_entries.flow.async_init(
            DOMAIN, context={"source": config_entries.SOURCE_USER}, data=CONFIG
        )
        await hass.async_block_till_done()
    assert result["type"] == "create_entry"
    assert result["data"] == CONFIG
    assert result["result"].domain == "aquahawk_meters"
    assert hass.config_entries.async_entries("aquahawk") == [legacy]
    assert legacy.data == CONFIG


async def test_refresh_failures_and_metadata_cache(hass, client, values):
    entry = MockConfigEntry(domain=DOMAIN, data=CONFIG)
    entry.add_to_hass(hass)
    session = Mock(close=AsyncMock())
    coordinator = AquaHawkCoordinator(hass, entry, client, session)

    async def fetch(meter, now):
        if meter.meter_number == "METER-02":
            raise aiohttp.ClientConnectionError()
        return values

    coordinator._meter_data = fetch
    data = await coordinator._async_update_data()
    assert data.values["METER-01"]["reading"] == 12345.5
    assert data.values["METER-02"] == {}
    await coordinator._async_update_data()
    client.get_meters.assert_awaited_once()
    client.authenticate.side_effect = AuthenticationError()
    with pytest.raises(ConfigEntryAuthFailed):
        await coordinator._async_update_data()
    client.authenticate.side_effect = aiohttp.ClientConnectionError()
    with pytest.raises(UpdateFailed):
        await coordinator._async_update_data()
    await coordinator.async_shutdown()
    session.detach.assert_called_once()


async def test_setup_discovery_refresh_unload(hass, client, values):
    entry = MockConfigEntry(domain=DOMAIN, data=CONFIG)
    entry.add_to_hass(hass)
    # Exercise the real HA sensor platform without installing the published client.
    with (
        patch("custom_components.aquahawk_meters.AquaHawkClient", return_value=client),
        patch(
            "custom_components.aquahawk_meters.coordinator.AquaHawkCoordinator._meter_data",
            new=AsyncMock(return_value=values),
        ),
        patch(
            "homeassistant.requirements.async_get_integration_with_requirements",
            wraps=__import__(
                "homeassistant.loader", fromlist=["async_get_integration"]
            ).async_get_integration,
        ),
    ):
        assert await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()
        registry = er.async_get(hass)
        entities = er.async_entries_for_config_entry(registry, entry.entry_id)
        assert len(entities) == 3 + 2 * len(DESCRIPTIONS)
        ids = {entity.unique_id for entity in entities}
        assert all(unique_id.startswith("aquahawk_meters-") for unique_id in ids)
        assert f"{DOMAIN}-ACCOUNT-01-{Period.PERIOD_TODAY}" in ids
        assert f"{DOMAIN}-ACCOUNT-01-{Period.PERIOD_THIS_YEAR}" in ids
        assert (
            len(dr.async_entries_for_config_entry(dr.async_get(hass), entry.entry_id))
            == 2
        )
        reading_entities = [e for e in entities if e.unique_id.endswith("-reading")]
        for entity in reading_entities:
            state = hass.states.get(entity.entity_id)
            assert state.state == "12345.5"
            assert state.attributes["state_class"] == "total_increasing"
            assert state.attributes["unit_of_measurement"] == "gal"
        coordinator = hass.data[DOMAIN][entry.entry_id]
        coordinator.async_set_updated_data(
            AccountData(
                meters=coordinator.meters, values={"METER-01": values, "METER-02": {}}
            )
        )
        await hass.async_block_till_done()
        assert (
            sum(
                hass.states.get(e.entity_id).state == STATE_UNAVAILABLE
                for e in reading_entities
            )
            == 1
        )
        # Metadata discovery adds a new device without reassigning old history.
        client.get_meters.return_value.append(Meter("METER-03", "Water"))
        coordinator.meters = {m.meter_number: m for m in client.get_meters.return_value}
        coordinator.async_set_updated_data(
            AccountData(
                meters=coordinator.meters,
                values={m: values for m in coordinator.meters},
            )
        )
        await hass.async_block_till_done()
        entities = er.async_entries_for_config_entry(registry, entry.entry_id)
        assert len(entities) == 3 + 3 * len(DESCRIPTIONS)
        assert ids <= {entity.unique_id for entity in entities}
        ids = {entity.unique_id for entity in entities}
        # Removing a meter makes it unavailable while registry identity survives.
        remaining = {
            key: meter for key, meter in coordinator.meters.items() if key != "METER-01"
        }
        coordinator.async_set_updated_data(
            AccountData(meters=remaining, values={key: values for key in remaining})
        )
        await hass.async_block_till_done()
        removed = next(e for e in reading_entities if "METER-01" in e.unique_id)
        assert hass.states.get(removed.entity_id).state == STATE_UNAVAILABLE
        assert await hass.config_entries.async_unload(entry.entry_id)
        assert entry.entry_id not in hass.data[DOMAIN]
        assert coordinator.session.closed
        # Repeat setup keeps the device/entity registry identities.
        assert await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()
        assert {
            e.unique_id
            for e in er.async_entries_for_config_entry(registry, entry.entry_id)
        } == ids
        assert await hass.config_entries.async_unload(entry.entry_id)


async def test_first_refresh_failure_closes_session(hass, client):
    entry = MockConfigEntry(domain=DOMAIN, data=CONFIG)
    entry.add_to_hass(hass)
    client.authenticate.side_effect = AuthenticationError()
    session = aiohttp.ClientSession()
    session_connector = session.connector
    with (
        patch("custom_components.aquahawk_meters.AquaHawkClient", return_value=client),
        patch(
            "custom_components.aquahawk_meters.async_create_clientsession",
            return_value=session,
        ),
        patch(
            "custom_components.aquahawk_meters.coordinator.AquaHawkCoordinator.async_config_entry_first_refresh",
            side_effect=ConfigEntryAuthFailed(),
        ),
    ):
        with pytest.raises(ConfigEntryAuthFailed):
            await async_setup_entry(hass, entry)
    assert session.closed
    # A plain test session owns its connector; the HA helper shares one.
    await session_connector.close()
    assert entry.entry_id not in hass.data.get(DOMAIN, {})
    client.close.assert_awaited_once()


async def test_identity_isolation_and_no_readings(hass, client):
    entry = MockConfigEntry(domain=DOMAIN, data=CONFIG)
    entry.add_to_hass(hass)
    coordinator = AquaHawkCoordinator(hass, entry, client, Mock(close=AsyncMock()))
    coordinator.async_set_updated_data(AccountData())
    sensor = AquaHawkMeterSensor(
        coordinator, Meter("ONE", "Water"), "Water", DESCRIPTIONS[0]
    )
    assert not sensor.available
    assert sensor.native_value is None
    other_client = Mock(account_number="ACCOUNT-01", hostname="other.aquahawk.us")
    other = Mock(data=AccountData(), client=other_client)
    other_sensor = AquaHawkMeterSensor(
        other, Meter("ONE", "Water"), "Water", DESCRIPTIONS[0]
    )
    assert sensor.unique_id != other_sensor.unique_id
    await coordinator.async_shutdown()


@pytest.mark.parametrize(
    "meter_name,reading,daily,rolling",
    [("water", 2345, 24, 72), ("irrigation", 12345.5, 40, 120)],
)
@pytest.mark.parametrize("query_day", [21, 22, 24])
async def test_real_meter_windows_and_reading(
    hass, client, meter_name, reading, daily, rolling, query_day
):
    import json
    from pathlib import Path

    entry = MockConfigEntry(domain=DOMAIN, data=CONFIG)
    entry.add_to_hass(hass)
    coordinator = AquaHawkCoordinator(hass, entry, client, Mock())
    usage = [
        Usage.from_dict(
            json.loads(
                (
                    Path(__file__).parents[1]
                    / "client"
                    / "fixtures"
                    / f"{meter_name}-{interval}.json"
                ).read_text()
            )
        )
        for interval in ["hour", "day"]
    ]
    client.get_usage_window = AsyncMock(side_effect=usage)
    values = await coordinator._meter_data(
        Meter("METER-01", meter_name),
        datetime(2026, 12, query_day, 18, tzinfo=timezone.utc),
    )
    assert values["reading"] == reading
    assert values["reading_time"] == datetime(2026, 12, 21, 12, tzinfo=timezone.utc)
    assert values["daily"] == daily
    assert values["last_24_hours"] == rolling  # latest reported window, despite lag
    assert values["usage_as_of"] == datetime(2026, 12, 21, 12, tzinfo=timezone.utc)
    assert values["usage_end"] == datetime(2026, 12, 21, 13, tzinfo=timezone.utc)
    assert values["monthly"] is None  # fixture does not cover a full month
    assert values["yearly"] is None
    assert client.get_usage_window.call_count == 2
    await coordinator.async_shutdown()


async def test_empty_discovery_and_failed_discovery_preserve_aggregates(hass, client):
    entry = MockConfigEntry(domain=DOMAIN, data=CONFIG)
    entry.add_to_hass(hass)
    coordinator = AquaHawkCoordinator(hass, entry, client, Mock())
    client.get_meters.return_value = []
    data = await coordinator._async_update_data()
    assert data.meters == {}
    assert set(data.account) == {Period.PERIOD_TODAY, Period.PERIOD_THIS_YEAR}
    coordinator._metadata_updated = None
    client.get_meters.side_effect = aiohttp.ClientResponseError(None, (), status=404)
    data = await coordinator._async_update_data()
    assert data.meters == {}
    client.get_usage_window.assert_awaited()
    await coordinator.async_shutdown()


async def test_reauth_preserves_entry(hass):
    entry = MockConfigEntry(domain=DOMAIN, data=CONFIG)
    entry.add_to_hass(hass)
    with (
        patch(
            "custom_components.aquahawk_meters.config_flow.validate_auth",
            new=AsyncMock(),
        ),
        patch(
            "homeassistant.config_entries.ConfigEntries.async_reload",
            new=AsyncMock(return_value=True),
        ),
    ):
        result = await hass.config_entries.flow.async_init(
            DOMAIN,
            context={
                "source": config_entries.SOURCE_REAUTH,
                "entry_id": entry.entry_id,
            },
            data=CONFIG,
        )
        assert result["step_id"] == "reauth_confirm"
        result = await hass.config_entries.flow.async_configure(
            result["flow_id"], {"username": "new-user", "password": "new-pass"}
        )
        await hass.async_block_till_done()
    assert result["type"] == "abort"
    assert result["reason"] == "reauth_successful"
    assert len(hass.config_entries.async_entries(DOMAIN)) == 1
    assert entry.data["username"] == "new-user"
    assert entry.data["account_number"] == CONFIG["account_number"]


async def test_midnight_does_not_discard_physical_reading(hass, client):
    import json
    from pathlib import Path

    entry = MockConfigEntry(domain=DOMAIN, data=CONFIG)
    entry.add_to_hass(hass)
    coordinator = AquaHawkCoordinator(hass, entry, client, Mock())
    hourly = Usage.from_dict(
        json.loads((Path(__file__).parent / "fixtures" / "water-hour.json").read_text())
    )
    reading_row = next(row for row in hourly.timeseries if row.water_use_reading)
    reading_row.timestamp = "2027-01-01T04:00:00Z"
    client.get_usage_window = AsyncMock(return_value=hourly)
    values = await coordinator._meter_data(
        Meter("METER-01", "Water"), datetime(2027, 1, 1, 5, tzinfo=timezone.utc)
    )
    assert values["reading"] == 2345
    assert values.get("daily") is None
    assert values.get("yearly") is None
    client.get_usage_window.assert_awaited_once()
    await coordinator.async_shutdown()


async def test_query_diagnostics_overwrite_and_survive_failures(hass, client, tmp_path):
    import json

    from custom_components.aquahawk_meters.sensor import AquaHawkQuerySensor

    entry = MockConfigEntry(domain=DOMAIN, data=CONFIG)
    entry.add_to_hass(hass)
    coordinator = AquaHawkCoordinator(hass, entry, client, Mock())
    coordinator.response_path = tmp_path / entry.entry_id / "response.json"
    sensor = AquaHawkQuerySensor(coordinator, entry)
    assert not sensor.available
    assert sensor.native_value is None
    payload = {"success": True, "timeseries": [{"waterUse": {"gallons": 40}}]}
    before = datetime.now(timezone.utc)
    await client.on_response(payload)
    timestamp = sensor.native_value
    assert before <= timestamp <= datetime.now(timezone.utc)
    assert sensor.available
    assert json.loads(coordinator.response_path.read_text()) == payload
    assert sensor.extra_state_attributes["response_file"] == str(
        coordinator.response_path
    )
    error_payload = {"success": False, "message": "query failed"}
    await client.on_response(error_payload)
    assert json.loads(coordinator.response_path.read_text()) == error_payload
    assert sensor.native_value == timestamp
    coordinator.last_update_success = False
    assert sensor.available
    with patch(
        "custom_components.aquahawk_meters.coordinator.json.dump", side_effect=OSError
    ):
        await client.on_response(payload)
    assert sensor.native_value >= timestamp
    assert json.loads(coordinator.response_path.read_text()) == error_payload
    assert list(coordinator.response_path.parent.iterdir()) == [
        coordinator.response_path
    ]
    await coordinator.async_shutdown()


async def test_query_response_file_isolated_per_account(hass, client):
    first = MockConfigEntry(domain=DOMAIN, data=CONFIG)
    second = MockConfigEntry(domain=DOMAIN, data={**CONFIG, "account_number": "OTHER"})
    first.add_to_hass(hass)
    second.add_to_hass(hass)
    coordinators = [
        AquaHawkCoordinator(hass, entry, client, Mock()) for entry in (first, second)
    ]
    assert coordinators[0].response_path != coordinators[1].response_path
    for coordinator in coordinators:
        await coordinator.async_shutdown()


@pytest.mark.parametrize(
    "observation",
    [
        datetime(2026, 12, 21, 7),
        datetime(2026, 12, 31, 23),  # fetch in a new year, retain reported year
        datetime(2026, 11, 1, 7),  # rolling window spans the DST change
        datetime(2027, 1, 1, 0),  # first reported bucket of a new year
    ],
)
async def test_delayed_portal_windows(hass, client, observation):
    zone = ZoneInfo("America/New_York")
    as_of = observation.replace(tzinfo=zone)
    end = as_of.astimezone(timezone.utc) + timedelta(hours=1)
    now = end + timedelta(hours=30)

    def row(start, finish, interval, gallons):
        return Interval(
            interval=interval,
            timezone=zone.key,
            timestamp=start.isoformat(),
            start_time=start,
            end_time=finish,
            msec=int((finish - start).total_seconds() * 1000),
            water_use=WaterUsage(gallons=gallons) if gallons is not None else None,
        )

    hourly_rows = [
        row(
            end - timedelta(hours=i + 1),
            end - timedelta(hours=i),
            IntervalType.ONE_HOUR,
            5,
        )
        for i in range(48)
    ]
    # The API returns empty trailing buckets and extra boundary rows.
    hourly_rows.append(row(end, now, IntervalType.ONE_HOUR, None))
    hourly_rows.append(row(now, now + timedelta(hours=1), IntervalType.ONE_HOUR, 999))
    hourly = Usage(True, "success", len(hourly_rows), hourly_rows)
    daily_rows = []
    rolling_start = calendar_start(as_of, "day") - timedelta(days=364)
    start = min(calendar_start(as_of, "year"), rolling_start)
    while start <= as_of:
        finish = start + timedelta(days=1)
        daily_rows.append(row(start, finish, IntervalType.ONE_DAY, 120))
        start = finish
    daily_rows.append(row(start, start + timedelta(days=1), IntervalType.ONE_DAY, None))
    daily = Usage(True, "success", len(daily_rows), daily_rows)
    client.get_usage_window = AsyncMock(side_effect=[hourly, daily])
    entry = MockConfigEntry(domain=DOMAIN, data=CONFIG)
    entry.add_to_hass(hass)
    coordinator = AquaHawkCoordinator(hass, entry, client, Mock())
    meter = Meter("METER-02", "Irrigation")
    values = await coordinator._meter_data(meter, now)
    assert values["last_24_hours"] == 120
    assert values["daily"] == 120
    assert values["monthly"] == as_of.day * 120
    assert values["yearly"] == as_of.timetuple().tm_yday * 120
    assert values["last_365_days"] == 365 * 120
    assert values["usage_as_of"] == as_of
    assert values["usage_end"] == end
    assert client.get_usage_window.call_args_list[0].args[0] == now - timedelta(days=7)
    assert client.get_usage_window.call_args_list[1].args[0] == rolling_start
    coordinator.async_set_updated_data(
        AccountData(
            meters={meter.meter_number: meter}, values={meter.meter_number: values}
        )
    )
    for description in DESCRIPTIONS:
        sensor = AquaHawkMeterSensor(coordinator, meter, "Irrigation", description)
        if description.key in {
            "daily",
            "last_24_hours",
            "monthly",
            "yearly",
            "last_365_days",
        }:
            assert sensor.available
            assert sensor.extra_state_attributes == {
                "as_of": as_of.isoformat(),
                "data_through": end.isoformat(),
            }
        elif description.key == "billing_period":
            assert not sensor.available  # no cycle configured
        else:
            assert sensor.extra_state_attributes is None

    # A gap within the reported rolling window must still be unavailable.
    hourly.timeseries[5].water_use = None
    # A missing bucket in the reported year invalidates longer totals.
    missing_day = calendar_start(as_of, "year")
    if as_of.date() != missing_day.date():
        daily.timeseries = [r for r in daily.timeseries if r.start_time != missing_day]
    else:
        daily.timeseries.pop(1)
    client.get_usage_window.side_effect = [hourly, daily]
    values = await coordinator._meter_data(meter, now)
    assert values["last_24_hours"] is None
    assert values["daily"] == 120
    assert values["last_365_days"] is None
    if as_of.date() != missing_day.date():
        assert values["yearly"] is None

    # A genuine zero remains available, with the same observation timestamp.
    for bucket in hourly.timeseries:
        if bucket.water_use is not None:
            bucket.water_use.gallons = 0
    hourly.timeseries[5].water_use = WaterUsage(gallons=0)
    client.get_usage_window.side_effect = [hourly, daily]
    values = await coordinator._meter_data(meter, now)
    assert values["last_24_hours"] == 0
    assert values["usage_as_of"] == as_of
    await coordinator.async_shutdown()


async def test_physical_reading_cache_survives_empty_window_and_restart(hass, client):
    from custom_components.aquahawk_meters.aquahawk_client.types import MeterReading

    entry = MockConfigEntry(domain=DOMAIN, data=CONFIG)
    entry.add_to_hass(hass)
    meter = Meter("METER-01", "Water")
    now = datetime(2026, 12, 24, 12, tzinfo=timezone.utc)
    reading = MeterReading(1000, now - timedelta(days=3))
    coordinator = AquaHawkCoordinator(hass, entry, client, Mock())
    assert await coordinator._retain_reading(meter, reading, now) == reading
    older = MeterReading(900, now - timedelta(days=4))
    future = MeterReading(1200, now + timedelta(hours=1))
    assert await coordinator._retain_reading(meter, older, now) == reading
    assert await coordinator._retain_reading(meter, future, now) == reading
    corrected = MeterReading(999, reading.timestamp)
    assert await coordinator._retain_reading(meter, corrected, now) == corrected
    await coordinator.async_shutdown()

    coordinator = AquaHawkCoordinator(hass, entry, client, Mock())
    client.get_usage_window = AsyncMock(return_value=Usage(True, "success", 0, []))
    values = await coordinator._meter_data(meter, now + timedelta(days=8))
    assert values["reading"] == 999
    assert values["reading_time"] == reading.timestamp
    assert values.get("daily") is None
    other = await coordinator._meter_data(Meter("OTHER"), now)
    assert other["reading"] is None
    await coordinator.async_shutdown()


async def test_account_today_follows_delayed_observation(hass, client):
    zone = ZoneInfo("America/New_York")
    observation = datetime(2026, 12, 21, 7, tzinfo=zone)
    end = observation.astimezone(timezone.utc) + timedelta(hours=1)
    now = end + timedelta(hours=72)
    day_start = calendar_start(observation, "day")

    def row(start, finish, interval, gallons):
        return Interval(
            interval=interval,
            timezone=zone.key,
            timestamp=start.isoformat(),
            start_time=start,
            end_time=finish,
            msec=0,
            water_use=WaterUsage(gallons=gallons) if gallons is not None else None,
        )

    hourly = Usage(
        True,
        "success",
        2,
        [
            row(observation, end, IntervalType.ONE_HOUR, 8),
            row(end, end + timedelta(hours=1), IntervalType.ONE_HOUR, None),
        ],
    )
    daily = Usage(
        True,
        "success",
        3,
        [
            row(day_start - timedelta(days=1), day_start, IntervalType.ONE_DAY, 999),
            row(day_start, day_start + timedelta(days=1), IntervalType.ONE_DAY, 64),
            row(
                day_start + timedelta(days=1),
                day_start + timedelta(days=2),
                IntervalType.ONE_DAY,
                None,
            ),
        ],
    )
    entry = MockConfigEntry(domain=DOMAIN, data=CONFIG)
    entry.add_to_hass(hass)
    coordinator = AquaHawkCoordinator(hass, entry, client, Mock())
    client.get_usage_window.side_effect = [hourly, daily]
    assert await coordinator._account_today(now) == 64
    assert client.get_usage_window.call_args_list[0].args == (
        now - timedelta(days=7),
        now,
        IntervalType.ONE_HOUR,
    )
    assert client.get_usage_window.call_args_list[1].args == (
        day_start,
        end,
        IntervalType.ONE_DAY,
    )
    daily.timeseries[1].water_use = WaterUsage(gallons=0)
    client.get_usage_window.side_effect = [hourly, daily]
    assert await coordinator._account_today(now) == 0
    daily.timeseries[1].water_use = None
    client.get_usage_window.side_effect = [hourly, daily]
    assert await coordinator._account_today(now) is None
    client.get_usage_window.side_effect = None
    client.get_usage_window.return_value = Usage(True, "success", 0, [])
    assert await coordinator._account_today(now) is None
    await coordinator.async_shutdown()
