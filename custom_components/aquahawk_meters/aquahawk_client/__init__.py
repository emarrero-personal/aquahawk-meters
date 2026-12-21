"""Define the aquahawk_client package."""

from .client import AquaHawkClient, AuthenticationError, ResponseError  # noqa: F401
from .types import Meter, MeterReading  # noqa: F401
