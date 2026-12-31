"""Hook orchestration for hass-favicon (100% native source patching, zero JS injection)."""

from collections.abc import MutableMapping
import logging
from typing import Any

from homeassistant.components import frontend
from homeassistant.const import EVENT_HOMEASSISTANT_STARTED
from homeassistant.core import HomeAssistant

from .const import (
    CONF_HIDE_HELP_LINK,
    CONF_HIDE_OHF_LOGO,
    CONF_ICON_PATH,
    CONF_TITLE,
    DOMAIN,
)
from .icons import find_icons
from .patcher import apply_source_patches, invalidate_auth_oidc_caches, restore_source_patches
from .routes import (
    DATA_ICON_FILES,
    DATA_INJECT_ENABLED,
    DATA_ROUTE_OVERRIDES,
    install_runtime_route_overrides,
    restore_runtime_route_overrides,
    update_route_icon_paths,
)

_LOGGER: logging.Logger = logging.getLogger(f"{__package__}.hooks")


def ensure_domain_data(hass: HomeAssistant) -> MutableMapping[str, Any]:
    """Initialize and return integration runtime state."""
    data: MutableMapping[str, Any] = hass.data.setdefault(DOMAIN, {})
    data.setdefault("manifest_icons", frontend.MANIFEST_JSON["icons"].copy())
    data.setdefault(DATA_ROUTE_OVERRIDES, {})
    data.setdefault(DATA_ICON_FILES, {})
    data.setdefault(DATA_INJECT_ENABLED, False)
    return data


def clear_index_template_cache(hass: HomeAssistant) -> None:
    """Clear frontend IndexView template caches so patched index.html reloads from disk."""
    for resource in hass.http.app.router.resources():
        if isinstance(resource, frontend.IndexView):
            resource._template_cache = None  # noqa: SLF001
            continue
        for route in resource:
            view = getattr(route.handler, "__self__", None)
            if isinstance(view, frontend.IndexView):
                view._template_cache = None  # noqa: SLF001

    if hasattr(frontend.IndexView, "_template_cache"):
        frontend.IndexView._template_cache = None  # type: ignore[attr-defined]  # noqa: SLF001


def _apply_disk_work(
    hass: HomeAssistant,
    config_data: MutableMapping[str, Any],
) -> dict[str, Any]:
    """Run all filesystem operations off the event loop."""
    icons = find_icons(hass, config_data.get(CONF_ICON_PATH, None))
    stats = apply_source_patches(
        hass,
        icons,
        config_data.get(CONF_TITLE, None),
        bool(config_data.get(CONF_HIDE_OHF_LOGO, False)),
        bool(config_data.get(CONF_HIDE_HELP_LINK, False)),
    )
    update_route_icon_paths(hass, icons)
    return stats


async def apply_hooks(
    hass: HomeAssistant,
    config_data: MutableMapping[str, Any] | None = None,
) -> bool:
    """Apply direct source file patches, manifest branding, and root icon routes."""
    data = ensure_domain_data(hass)
    if config_data is None:
        config_data = data

    title = config_data.get(CONF_TITLE, None)

    versioned_manifest = None
    try:
        stats = await hass.loop.run_in_executor(
            None, _apply_disk_work, hass, dict(config_data)
        )
        versioned_manifest = stats.get("versioned_manifest")
    except Exception as err:  # noqa: BLE001
        _LOGGER.error("[apply_hooks] Failed to apply source file patches: %s", err)

    install_runtime_route_overrides(hass)
    data[DATA_INJECT_ENABLED] = True
    clear_index_template_cache(hass)

    if versioned_manifest:
        frontend.add_manifest_json_key("icons", versioned_manifest)
    else:
        frontend.add_manifest_json_key("icons", data["manifest_icons"].copy())

    frontend.add_manifest_json_key("name", title or "Home Assistant")
    frontend.add_manifest_json_key("short_name", title or "Assistant")

    # If HA is still starting and auth_oidc loads after favicon, invalidate OIDC caches once startup completes
    if not hass.is_running:
        hass.bus.async_listen_once(EVENT_HOMEASSISTANT_STARTED, lambda _ev: invalidate_auth_oidc_caches())

    return True


async def async_remove_hooks(hass: HomeAssistant) -> bool:
    """Restore original source files, manifest, and route handlers."""
    data = hass.data.get(DOMAIN)
    if not data:
        return True

    data[DATA_INJECT_ENABLED] = False
    try:
        await hass.loop.run_in_executor(None, restore_source_patches, hass)
    except Exception as err:  # noqa: BLE001
        _LOGGER.error("[async_remove_hooks] Failed to restore source files: %s", err)

    clear_index_template_cache(hass)
    frontend.add_manifest_json_key("icons", data["manifest_icons"].copy())
    frontend.add_manifest_json_key("name", "Home Assistant")
    frontend.add_manifest_json_key("short_name", "Assistant")
    restore_runtime_route_overrides(hass)
    return True
