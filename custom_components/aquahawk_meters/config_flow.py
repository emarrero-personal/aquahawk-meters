import logging
from typing import Any, Dict, Optional

import aiohttp
import homeassistant.helpers.config_validation as cv
import voluptuous as vol
from homeassistant import config_entries, core
from homeassistant.core import callback
from homeassistant.helpers.aiohttp_client import async_create_clientsession

from .aquahawk_client import AquaHawkClient, AuthenticationError
from .const import (
    CONF_ACCOUNT_NUMBER,
    CONF_BILLING_START_DAY,
    CONF_HOSTNAME,
    CONF_PASSWORD,
    CONF_USERNAME,
    DOMAIN,
)

_LOGGER = logging.getLogger(__name__)

AUTH_SCHEMA = vol.Schema(
    {
        vol.Required(CONF_ACCOUNT_NUMBER): cv.string,
        vol.Required(CONF_HOSTNAME): cv.string,
        vol.Required(CONF_USERNAME): cv.string,
        vol.Required(CONF_PASSWORD): cv.string,
    }
)


async def validate_auth(
    account_number: str,
    hostname: str,
    username: str,
    password: str,
    hass: core.HomeAssistant,
) -> None:
    """Validate credentials using an isolated, temporary utility session."""
    session = async_create_clientsession(
        hass, auto_cleanup=False, cookie_jar=aiohttp.CookieJar()
    )
    try:
        aquahawk = AquaHawkClient(
            account_number, hostname, username, password, session=session
        )
        await aquahawk.authenticate()
    except (aiohttp.ClientError, TimeoutError, ValueError) as err:
        # Exception messages and tracebacks can contain request URLs or credentials.
        _LOGGER.warning(
            "AquaHawk connection validation failed: %s (HTTP status: %s)",
            type(err).__name__,
            getattr(err, "status", None),
        )
        raise
    finally:
        session.detach()


class AquahawkConfigFlow(config_entries.ConfigFlow, domain=DOMAIN):
    """AquaHawk Custom config flow."""

    data: Optional[Dict[str, Any]]

    @staticmethod
    @callback
    def async_get_options_flow(config_entry):
        return AquaHawkOptionsFlow()

    async def async_step_user(self, user_input: Optional[Dict[str, Any]] = None):
        """Invoked when a user initiates a flow via the user interface."""
        errors: Dict[str, str] = {}
        if user_input is not None:
            try:
                await validate_auth(
                    user_input[CONF_ACCOUNT_NUMBER],
                    user_input[CONF_HOSTNAME],
                    user_input[CONF_USERNAME],
                    user_input[CONF_PASSWORD],
                    self.hass,
                )
            except AuthenticationError:
                errors["base"] = "auth"
            except (aiohttp.ClientError, TimeoutError, ValueError):
                errors["base"] = "cannot_connect"
            if not errors:
                return self.async_create_entry(title="AquaHawk Meters", data=user_input)

        return self.async_show_form(
            step_id="user", data_schema=AUTH_SCHEMA, errors=errors
        )

    async def async_step_reauth(self, entry_data):
        """Update credentials on the existing entry without losing history."""
        return await self.async_step_reauth_confirm()

    async def async_step_reauth_confirm(self, user_input=None):
        errors = {}
        if user_input is not None:
            entry = self._get_reauth_entry()
            data = {**entry.data, **user_input}
            try:
                await validate_auth(
                    data[CONF_ACCOUNT_NUMBER],
                    data[CONF_HOSTNAME],
                    data[CONF_USERNAME],
                    data[CONF_PASSWORD],
                    self.hass,
                )
            except AuthenticationError:
                errors["base"] = "auth"
            except (aiohttp.ClientError, TimeoutError, ValueError):
                errors["base"] = "cannot_connect"
            else:
                return self.async_update_reload_and_abort(entry, data_updates=data)
        return self.async_show_form(
            step_id="reauth_confirm",
            data_schema=vol.Schema(
                {
                    vol.Required(CONF_USERNAME): cv.string,
                    vol.Required(CONF_PASSWORD): cv.string,
                }
            ),
            errors=errors,
        )


class AquaHawkOptionsFlow(config_entries.OptionsFlow):
    """Configure a billing boundary without guessing utility-specific schedules."""

    async def async_step_init(self, user_input=None):
        if user_input is not None:
            return self.async_create_entry(title="", data=user_input)
        return self.async_show_form(
            step_id="init",
            data_schema=vol.Schema(
                {
                    vol.Required(
                        CONF_BILLING_START_DAY,
                        default=self.config_entry.options.get(
                            CONF_BILLING_START_DAY, 0
                        ),
                    ): vol.All(vol.Coerce(int), vol.Range(min=0, max=31)),
                }
            ),
        )
