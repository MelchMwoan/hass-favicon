"""Initialize hass-favicon."""

from collections.abc import Callable
import logging

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers.typing import ConfigType

from .const import CONF_KEYS, DOMAIN
from .hooks import apply_hooks, remove_hooks
from .runtime import ensure_domain_data

_LOGGER: logging.Logger = logging.getLogger(__name__)
CONFIG_SCHEMA: Callable[[dict], dict] = cv.empty_config_schema(DOMAIN)


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Set up from a config entry."""
    _LOGGER.debug("[async_setup_entry] entry.data: %s", entry.data)

    data = ensure_domain_data(hass)
    entry.add_update_listener(_update_listener)

    merged_conf = {**dict(entry.data), **dict(entry.options)}
    for key in CONF_KEYS:
        data.pop(key, None)
    data.update(merged_conf)
    return await apply_hooks(hass, merged_conf)


async def async_setup(hass: HomeAssistant, config: ConfigType) -> bool:
    """Initial hass-favicon setup."""
    data = ensure_domain_data(hass)
    _LOGGER.debug("[async_setup] get_template: %s", data["get_template"])
    _LOGGER.debug("[async_setup] manifest_icons: %s", data["manifest_icons"])

    conf = config.get(DOMAIN)
    if not conf:
        return True
    for key in CONF_KEYS:
        data.pop(key, None)
    data.update(conf)
    return await apply_hooks(hass)


async def async_remove_entry(hass: HomeAssistant, _: ConfigEntry) -> bool:
    """Run before unload."""
    return remove_hooks(hass)


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Unload a config entry."""
    _LOGGER.info("Unloading: %s", entry.data)
    return remove_hooks(hass)


async def async_reload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Reload a config entry."""
    _LOGGER.info("Reloading: %s", entry.data)
    await async_remove_entry(hass, entry)
    return await async_setup_entry(hass, entry)


async def _update_listener(hass: HomeAssistant, config_entry: ConfigEntry) -> bool:
    conf = {**dict(config_entry.data), **dict(config_entry.options)}
    data = ensure_domain_data(hass)
    for key in CONF_KEYS:
        data.pop(key, None)
    data.update(conf)
    return await apply_hooks(hass, conf)
