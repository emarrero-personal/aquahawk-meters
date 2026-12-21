"""AquaHawk custom integration."""

import aiohttp
from homeassistant import config_entries, core
from homeassistant.const import Platform
from homeassistant.helpers.aiohttp_client import async_create_clientsession

from .aquahawk_client import AquaHawkClient
from .const import (
    CONF_ACCOUNT_NUMBER,
    CONF_HOSTNAME,
    CONF_PASSWORD,
    CONF_USERNAME,
    DOMAIN,
)
from .coordinator import AquaHawkCoordinator

PLATFORMS = [Platform.SENSOR]


async def async_setup_entry(
    hass: core.HomeAssistant, entry: config_entries.ConfigEntry
) -> bool:
    config = {**entry.data, **entry.options}
    # Each account owns a separate cookie jar; never share utility login cookies.
    session = async_create_clientsession(
        hass, auto_cleanup=False, cookie_jar=aiohttp.CookieJar()
    )
    client = AquaHawkClient(
        config[CONF_ACCOUNT_NUMBER],
        config[CONF_HOSTNAME],
        config[CONF_USERNAME],
        config[CONF_PASSWORD],
        session=session,
    )
    coordinator = AquaHawkCoordinator(hass, entry, client, session)
    try:
        await coordinator.async_config_entry_first_refresh()
        hass.data.setdefault(DOMAIN, {})[entry.entry_id] = coordinator
        await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    except BaseException:
        hass.data.get(DOMAIN, {}).pop(entry.entry_id, None)
        await coordinator.async_shutdown()
        raise
    entry.async_on_unload(entry.add_update_listener(options_update_listener))
    return True


async def options_update_listener(hass, config_entry):
    await hass.config_entries.async_reload(config_entry.entry_id)


async def async_unload_entry(hass, entry):
    if not await hass.config_entries.async_unload_platforms(entry, PLATFORMS):
        return False
    coordinator = hass.data[DOMAIN].pop(entry.entry_id)
    await coordinator.async_shutdown()
    return True
