"""秦华燃气（西安）集成入口。"""

from __future__ import annotations

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant
from homeassistant.helpers.aiohttp_client import async_get_clientsession

from .api import QinhuaGasClient
from .const import CONF_OPENID, CONF_POLL_MINUTES, DEFAULT_POLL_MINUTES, DOMAIN
from .coordinator import QinhuaGasCoordinator

PLATFORMS: list[Platform] = [Platform.SENSOR]


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """建立客户端与协调器，并转发到 sensor 平台。"""
    session = async_get_clientsession(hass)
    client = QinhuaGasClient(session, entry.data[CONF_OPENID])

    poll_minutes = entry.options.get(
        CONF_POLL_MINUTES,
        entry.data.get(CONF_POLL_MINUTES, DEFAULT_POLL_MINUTES),
    )
    coordinator = QinhuaGasCoordinator(hass, entry, client, int(poll_minutes))
    await coordinator.async_config_entry_first_refresh()

    hass.data.setdefault(DOMAIN, {})[entry.entry_id] = coordinator
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    entry.async_on_unload(entry.add_update_listener(_async_update_listener))
    return True


async def _async_update_listener(hass: HomeAssistant, entry: ConfigEntry) -> None:
    await hass.config_entries.async_reload(entry.entry_id)


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    unload_ok = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
    if unload_ok:
        hass.data.get(DOMAIN, {}).pop(entry.entry_id, None)
    return unload_ok
