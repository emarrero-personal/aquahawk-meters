"""Define a base client for interacting with AquaHawk."""

import asyncio
import datetime
import json
import time
import urllib.parse
from typing import Dict, Optional

import aiohttp

from .types import IntervalType, Meter, Usage


class AquaHawkClient:
    def __init__(
        self,
        account_number,
        hostname,
        username,
        password,
        session: Optional[aiohttp.ClientSession] = None,
        http_schema: str = "https",
    ):
        self.account_number = account_number
        self.hostname = hostname
        self.username = username
        self.password = password
        self.http_schema = http_schema

        self._owns_session = session is None
        self._session = (
            session
            if session is not None
            else aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=30))
        )
        self._base_url = f"{self.http_schema}://{self.hostname}"
        self._authenticated = False
        self._auth_generation = 0
        self._auth_lock = asyncio.Lock()
        self.on_response = None

    async def close(self):
        """Close only a session created by this client."""
        if self._owns_session:
            await self._session.close()

    async def __aenter__(self):
        return self

    async def __aexit__(self, exc_type, exc, traceback):
        await self.close()

    async def http_get_request(self, uri: str, headers: Dict[str, str]) -> str:
        """
        Sends an HTTP GET request to the specified URI with the given headers.

        Args:
            uri (str): The URI to send the request to.
            headers (Dict[str, str]): The headers to include in the request.

        Returns:
            str: The response text from the server.

        Raises:
            HTTPError: If the response status code is not in the 200-299 range.
        """
        async with self._session.get(self._base_url + uri, headers=headers) as response:
            response.raise_for_status()
            return await response.text()

    async def http_post_request(self, uri, headers, data):
        """
        Sends an HTTP POST request.

        Args:
            uri (str): The URI to send the request to.
            headers (dict): The headers to include in the request.
            data (bytes): The data to include in the request body.

        Returns:
            The response object from the server.
        """
        async with self._session.post(
            self._base_url + uri, headers=headers, data=data
        ) as response:
            response.raise_for_status()
            return await response.json()

    async def get_usage(
        self,
        startTime: datetime.datetime,
        endTime: datetime.datetime,
        interval: IntervalType = IntervalType.ONE_DAY,
        *,
        meter_number: Optional[str] = None,
    ):
        """
        Retrieves water usage data for a specified time range and interval.

        Args:
            startTime (datetime.datetime): The start time of the time range.
            endTime (datetime.datetime): The end time of the time range.
            interval (aquahawk_types.IntervalType, optional):
                The interval at which to retrieve data.
                Defaults to aquahawk_types.IntervalType.ONE_DAY.
                The interval at which to retrieve data.
                Defaults to aquahawk_types.IntervalType.ONE_DAY.

        Returns:
            aquahawk_types.Usage: The water usage data for the specified time
                range and interval.
        """
        await self.authenticate()

        metrics = {
            "waterUse": True,
            "waterUseReading": True,
            "temperature": True,
            "rainfall": True,
        }

        params = {
            "_dc": int(time.time()),
            "districtName": self.hostname.split(".")[0],
            "accountNumber": self.account_number,
            "startTime": startTime.strftime("%Y-%m-%dT%H:%M:%S%z"),
            "endTime": endTime.strftime("%Y-%m-%dT%H:%M:%S%z"),
            "interval": interval.value,
            "extraStartTime": "true",
            "extraEndTime": "true",
            "metrics": json.dumps(metrics),
        }

        if meter_number is not None:
            params["meterNumber"] = meter_number

        query_string = urllib.parse.urlencode(params)

        json_text = await self._get_authenticated("/timeseries?" + query_string)
        data = await self._decode_response(json_text)
        if not isinstance(data, dict) or data.get("success") is not True:
            raise ResponseError("AquaHawk usage request failed")
        return Usage.from_dict(data)

    async def _decode_response(self, text):
        """Report data responses, excluding login bodies and request credentials."""
        data = json.loads(text)
        if self.on_response is not None:
            await self.on_response(data)
        return data

    async def _get_authenticated(self, uri):
        await self.authenticate()
        generation = self._auth_generation
        try:
            return await self.http_get_request(
                uri, headers={"accept": "application/json"}
            )
        except aiohttp.ClientResponseError as err:
            if err.status not in (401, 403):
                raise
        # Retry an expired session once; never retry other HTTP failures blindly.
        if generation == self._auth_generation:
            self._authenticated = False
        await self.authenticate()
        return await self.http_get_request(uri, headers={"accept": "application/json"})

    async def get_meters(self) -> list[Meter]:
        """Discover the configured account's meters, following offset pagination."""
        meters = {}
        start = 0
        limit = 100
        for page in range(1, 101):
            params = {
                "districtName": self.hostname.split(".")[0],
                "accountNumber": self.account_number,
                "page": page,
                "start": start,
                "limit": limit,
                "sort": "alertSeverityRank",
                "dir": "DESC",
            }
            data = await self._decode_response(
                await self._get_authenticated(
                    "/meters?" + urllib.parse.urlencode(params)
                )
            )
            if not isinstance(data, dict) or data.get("success") is not True:
                raise ResponseError("AquaHawk meter discovery failed")
            rows, total = data.get("meters"), data.get("total")
            if not isinstance(rows, list) or type(total) is not int or total < 0:
                raise ResponseError("Invalid meter response envelope")
            for row in rows:
                if not isinstance(row, dict):
                    raise ResponseError("Invalid meter record")
                # Check membership explicitly; never trust a server-side filter alone.
                if str(row.get("accountNumber")) != str(self.account_number):
                    continue
                if row.get("districtName") != self.hostname.split(".")[0]:
                    continue
                try:
                    meter = Meter.from_dict(row)
                except (ValueError, TypeError) as err:
                    raise ResponseError("Invalid meter metadata") from err
                meters[meter.meter_number] = meter
            start += len(rows)
            if start >= total:
                return list(meters.values())
            if not rows:
                raise ResponseError("Incomplete meter pagination")
        raise ResponseError("Meter pagination exceeded safety limit")

    async def get_usage_window(
        self,
        start: datetime.datetime,
        end: datetime.datetime,
        interval: IntervalType = IntervalType.ONE_HOUR,
        *,
        meter_number: Optional[str] = None,
    ) -> Usage:
        """Fetch an explicit aware calendar or rolling window.

        Boundaries should align with the requested interval. Use usage_total
        to exclude the provider's extra boundary buckets.
        """
        if start.tzinfo is None or end.tzinfo is None or end <= start:
            raise ValueError("A positive timezone-aware window is required")
        return await self.get_usage(start, end, interval, meter_number=meter_number)

    async def get_usage_today(self, *, meter_number: Optional[str] = None) -> Usage:
        """
        Gets the water usage for the current day.

        Creates a start time and end time for the current day, and calls the
        get_usage method with these times. The start time is set to 24 hours
        before the current time, and the end time is set to the current time.

        Returns:
            aquahawk_types.Usage: The water usage for the current day.

        """
        now = datetime.datetime.now(tz=datetime.timezone.utc)
        startTime = now - datetime.timedelta(days=1)
        endTime = now

        return await self.get_usage(startTime, endTime, meter_number=meter_number)

    async def get_usage_this_year(self, *, meter_number: Optional[str] = None) -> Usage:
        """
        Gets the water usage for the current year.

        Creates a start time and end time for the current year, and calls the
        get_usage method with these times and a "1 year" interval.

        Returns:
            aquahawk_types.Usage: The water usage for the current year.

        """
        startTime = datetime.datetime(datetime.date.today().year, 1, 1)
        endTime = datetime.datetime(datetime.date.today().year, 12, 31)

        return await self.get_usage(
            startTime, endTime, IntervalType.ONE_YEAR, meter_number=meter_number
        )

    async def authenticate(self):
        """
        Authenticates the client with the server.

        Raises:
            AuthenticationError: If authentication fails.

        Returns:
            None
        """
        async with self._auth_lock:
            if self._authenticated:
                return
            headers = {"accept": "application/json"}
            payload = {"username": self.username, "password": self.password}
            result = await self.http_post_request(
                "/login", data=payload, headers=headers
            )
            if not isinstance(result, dict) or result.get("success") is not True:
                raise AuthenticationError("Authentication failed")
            self._authenticated = True
            self._auth_generation += 1


class AuthenticationError(Exception):
    """Raised when authentication fails.

    Attributes:
        message -- explanation of the error
    """

    def __init__(self, message="Authentication failed."):
        self.message = message
        super().__init__(self.message)


class ResponseError(Exception):
    """Raised when AquaHawk reports an unsuccessful API request."""
