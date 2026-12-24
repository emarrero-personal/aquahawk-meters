"""Shared account and meter refreshes."""

import asyncio
import json
import logging
import os
import tempfile
from calendar import monthrange
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

import aiohttp
from homeassistant.exceptions import ConfigEntryAuthFailed
from homeassistant.helpers.storage import Store
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

from .aquahawk_client import AquaHawkClient, AuthenticationError
from .aquahawk_client.client import ResponseError
from .aquahawk_client.types import (
    IntervalType,
    Meter,
    MeterReading,
    calendar_start,
    latest_reading,
    usage_total,
    valid_number,
)
from .const import CONF_BILLING_START_DAY, DOMAIN, Period

_LOGGER = logging.getLogger(__name__)
DATA_ERRORS = (
    aiohttp.ClientError,
    TimeoutError,
    ResponseError,
    ValueError,
    TypeError,
    KeyError,
)


@dataclass
class AccountData:
    account: dict = field(default_factory=dict)
    meters: dict[str, Meter] = field(default_factory=dict)
    values: dict[str, dict] = field(default_factory=dict)


def latest_usage(usage):
    """Keep the legacy latest-bucket semantics, skipping empty trailing rows."""
    rows = [
        row
        for row in usage.timeseries
        if row.water_use is not None and valid_number(row.water_use.gallons)
    ]
    return max(rows, key=lambda row: row.start_time).water_use.gallons if rows else None


def billing_period_start(as_of: datetime, day: int) -> datetime:
    """Return the latest configured monthly cycle boundary in provider local time."""
    if not 1 <= day <= 31:
        raise ValueError("Billing start day must be between 1 and 31")
    month = calendar_start(as_of, "month")
    boundary = month.replace(day=min(day, monthrange(month.year, month.month)[1]))
    if as_of < boundary:
        previous = calendar_start(month - timedelta(days=1), "month")
        boundary = previous.replace(
            day=min(day, monthrange(previous.year, previous.month)[1])
        )
    return boundary


def reading_diagnostics(reading, now):
    """Expose physical observation age separately from successful query time."""
    if reading is None or reading.timestamp > now:
        return {"reading_age_hours": None, "reading_status": "no_reading"}
    age_hours = (now - reading.timestamp).total_seconds() / 3600
    return {
        "reading_age_hours": age_hours,
        "reading_status": "stale" if age_hours > 48 else "fresh",
    }


class AquaHawkCoordinator(DataUpdateCoordinator[AccountData]):
    def __init__(self, hass, entry, client: AquaHawkClient, session):
        super().__init__(
            hass,
            _LOGGER,
            config_entry=entry,
            name="AquaHawk",
            update_interval=timedelta(minutes=5),
        )
        self.billing_start_day = entry.options.get(CONF_BILLING_START_DAY, 0)
        self.last_successful_query = None
        self.response_path = Path(
            hass.config.path(".storage", DOMAIN, f"{entry.entry_id}.json")
        )
        self._response_lock = asyncio.Lock()
        client.on_response = self._async_record_response
        self.client = client
        self.session = session
        self.meters = {}
        self._metadata_updated = None
        self._requests = asyncio.Semaphore(2)
        self._reading_store = Store(hass, 1, f"{DOMAIN}.{entry.entry_id}.readings")
        self._reading_lock = asyncio.Lock()
        self._readings_loaded = False
        self._last_readings: dict[str, MeterReading] = {}

    async def _async_record_response(self, data):
        """Retain the latest JSON body and track successful data queries."""
        async with self._response_lock:
            if isinstance(data, dict) and data.get("success") is True:
                self.last_successful_query = datetime.now(timezone.utc)
            try:
                await self.hass.async_add_executor_job(self._write_response, data)
            except OSError:
                _LOGGER.warning("Could not save the latest AquaHawk JSON response")

    def _write_response(self, data):
        """Replace atomically so interrupted writes retain the previous response."""
        self.response_path.parent.mkdir(parents=True, exist_ok=True)
        temporary = None
        try:
            with tempfile.NamedTemporaryFile(
                mode="w", encoding="utf-8", dir=self.response_path.parent, delete=False
            ) as stream:
                temporary = Path(stream.name)
                json.dump(data, stream, indent=2)
                stream.write("\n")
            os.replace(temporary, self.response_path)
        finally:
            if temporary is not None:
                temporary.unlink(missing_ok=True)

    async def async_shutdown(self):
        await super().async_shutdown()
        await self.client.close()
        self.session.detach()

    async def _retain_reading(self, meter, reading, now):
        """Keep the last verified physical observation across delays and restarts."""
        async with self._reading_lock:
            if not self._readings_loaded:
                stored = await self._reading_store.async_load()
                if isinstance(stored, dict):
                    for number, record in stored.items():
                        if not isinstance(record, dict):
                            continue
                        try:
                            timestamp = datetime.fromisoformat(record["timestamp"])
                            gallons = record["gallons"]
                        except (KeyError, TypeError, ValueError):
                            continue
                        if (
                            timestamp.tzinfo is not None
                            and valid_number(gallons)
                            and gallons >= 0
                        ):
                            self._last_readings[number] = MeterReading(
                                gallons, timestamp
                            )
                self._readings_loaded = True

            number = meter.meter_number
            previous = self._last_readings.get(number)
            if previous is not None and previous.timestamp > now:
                previous = None
            if (
                reading is not None
                and reading.timestamp <= now
                and (previous is None or reading.timestamp >= previous.timestamp)
                and reading != previous
            ):
                self._last_readings[number] = reading
                await self._reading_store.async_save(
                    {
                        key: {
                            "gallons": value.gallons,
                            "timestamp": value.timestamp.isoformat(),
                        }
                        for key, value in self._last_readings.items()
                    }
                )
                return reading
            return previous

    async def _meter_data(self, meter, now):
        async with self._requests:
            # Include history before delayed observations, not just before query time.
            hourly = await self.client.get_usage_window(
                now - timedelta(days=7),
                now,
                IntervalType.ONE_HOUR,
                meter_number=meter.meter_number,
            )
            zones = {row.timezone for row in hourly.timeseries}
            if hourly.timeseries and len(zones) != 1:
                raise ValueError("Missing or inconsistent provider timezone")
            zone = ZoneInfo(zones.pop()) if zones else None
            reading = await self._retain_reading(meter, latest_reading(hourly), now)
            values = {
                "reading": reading.gallons if reading else None,
                "reading_time": reading.timestamp if reading else None,
                **reading_diagnostics(reading, datetime.now(timezone.utc)),
            }
            reported = [
                row
                for row in hourly.timeseries
                if row.interval == IntervalType.ONE_HOUR
                and row.start_time.tzinfo is not None
                and row.end_time.tzinfo is not None
                and now - timedelta(days=7) <= row.start_time < row.end_time <= now
                and row.water_use is not None
                and valid_number(row.water_use.gallons)
            ]
            if not reported:
                return values
            latest = max(reported, key=lambda row: row.start_time)
            # AquaHawk labels hourly buckets by their start (e.g. "7 AM").
            # Include that bucket in totals while exposing its observation label.
            as_of = latest.start_time.astimezone(zone)
            end = latest.end_time.astimezone(timezone.utc)
            values["usage_as_of"] = as_of
            values["usage_end"] = end
            values["last_24_hours"] = usage_total(
                hourly, end - timedelta(hours=24), end
            )
            year_start = calendar_start(as_of, "year")
            rolling_start = calendar_start(as_of, "day") - timedelta(days=364)
            daily = await self.client.get_usage_window(
                min(year_start, rolling_start),
                end,
                IntervalType.ONE_DAY,
                meter_number=meter.meter_number,
            )
            for key, period in [
                ("daily", "day"),
                ("monthly", "month"),
                ("yearly", "year"),
            ]:
                start = calendar_start(as_of, period)
                values[key] = (
                    usage_total(daily, start, end, partial_end=True)
                    if start < end
                    else None
                )
            values["last_365_days"] = usage_total(
                daily, rolling_start, end, partial_end=True
            )
            if self.billing_start_day:
                start = billing_period_start(as_of, self.billing_start_day)
                values["billing_period"] = usage_total(
                    daily, start, end, partial_end=True
                )
                values["billing_period_start"] = start
            return values

    async def _account_today(self, now):
        """Use the latest reported account observation, even when delayed."""
        start = now - timedelta(days=7)
        hourly = await self.client.get_usage_window(start, now, IntervalType.ONE_HOUR)
        rows = [
            row
            for row in hourly.timeseries
            if row.interval == IntervalType.ONE_HOUR
            and row.start_time.tzinfo is not None
            and row.end_time.tzinfo is not None
            and start <= row.start_time < row.end_time <= now
            and row.water_use is not None
            and valid_number(row.water_use.gallons)
        ]
        if not rows:
            return None
        latest = max(rows, key=lambda row: row.start_time)
        zones = {row.timezone for row in rows}
        if len(zones) != 1:
            raise ValueError("Inconsistent provider timezone")
        as_of = latest.start_time.astimezone(ZoneInfo(zones.pop()))
        end = latest.end_time.astimezone(timezone.utc)
        day_start = calendar_start(as_of, "day")
        daily = await self.client.get_usage_window(day_start, end, IntervalType.ONE_DAY)
        return usage_total(daily, day_start, end, partial_end=True)

    async def _async_update_data(self):
        now = datetime.now(timezone.utc).replace(minute=0, second=0, microsecond=0)
        try:
            await self.client.authenticate()
            if (
                self._metadata_updated is None
                or now - self._metadata_updated >= timedelta(hours=24)
            ):
                try:
                    discovered = await self.client.get_meters()
                except DATA_ERRORS:
                    # Accounts without meter details still retain their aggregates.
                    # Keep any previously discovered identities and retry next refresh.
                    _LOGGER.warning("AquaHawk meter discovery failed")
                else:
                    self.meters = {meter.meter_number: meter for meter in discovered}
                    self._metadata_updated = now
            data = AccountData(meters=dict(self.meters))
            data.account[Period.PERIOD_TODAY] = await self._account_today(now)
            data.account[Period.PERIOD_THIS_YEAR] = latest_usage(
                await self.client.get_usage_this_year()
            )

            async def fetch(meter):
                try:
                    data.values[meter.meter_number] = await self._meter_data(meter, now)
                except AuthenticationError:
                    raise
                except DATA_ERRORS:
                    # Do not retain stale state or imply success for a failed meter.
                    data.values[meter.meter_number] = {}
                    _LOGGER.warning("AquaHawk meter refresh failed")

            results = await asyncio.gather(
                *(fetch(meter) for meter in self.meters.values()),
                return_exceptions=True,
            )
            for result in results:
                if isinstance(result, BaseException):
                    raise result
            return data
        except AuthenticationError as err:
            raise ConfigEntryAuthFailed("AquaHawk authentication failed") from err
        except DATA_ERRORS as err:
            raise UpdateFailed("AquaHawk refresh failed") from err
