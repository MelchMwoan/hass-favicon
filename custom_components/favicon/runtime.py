"""Runtime data helpers for hass-favicon."""

from collections.abc import MutableMapping
from typing import Any

from homeassistant.components import frontend
from homeassistant.core import HomeAssistant

from .const import DOMAIN

DATA_ROUTE_OVERRIDES = "route_overrides"
DATA_INJECT_ENABLED = "inject_enabled"
DATA_AUTH_HTML = "auth_html"
DATA_AUTH_FRONTEND_PATH = "auth_frontend_path"
DATA_ROOT_FAVICON_PATH = "root_favicon_path"
DATA_ROOT_FAVICON_BYTES = "root_favicon_bytes"
DATA_ROOT_FAVICON_MTIME_NS = "root_favicon_mtime_ns"
DATA_APPLE_TOUCH_ICON_PATH = "apple_touch_icon_path"
DATA_APPLE_TOUCH_ICON_BYTES = "apple_touch_icon_bytes"
DATA_APPLE_TOUCH_ICON_MTIME_NS = "apple_touch_icon_mtime_ns"
DATA_SPLASH_ICON_PATH = "splash_icon_path"
DATA_SPLASH_ICON_BYTES = "splash_icon_bytes"
DATA_SPLASH_ICON_MTIME_NS = "splash_icon_mtime_ns"
DATA_INDEX_ICONS = "index_icons"
DATA_INDEX_TITLE = "index_title"
DATA_HEAD_PATCH = "head_patch"
DATA_SIDEBAR_PATCH = "sidebar_patch"
DATA_AUTH_SOURCE_HTML = "auth_source_html"
DATA_AUTH_SOURCE_PATH = "auth_source_path"


def ensure_domain_data(hass: HomeAssistant) -> MutableMapping[str, Any]:
    """Initialize and return integration runtime state."""
    data: MutableMapping[str, Any] = hass.data.setdefault(DOMAIN, {})
    data.setdefault("get_template", frontend.IndexView.get_template)
    data.setdefault("manifest_icons", frontend.MANIFEST_JSON["icons"].copy())
    data.setdefault(DATA_ROUTE_OVERRIDES, {})
    data.setdefault(DATA_INJECT_ENABLED, False)
    data.setdefault(DATA_AUTH_HTML, None)
    data.setdefault(DATA_AUTH_FRONTEND_PATH, None)
    data.setdefault(DATA_ROOT_FAVICON_PATH, None)
    data.setdefault(DATA_ROOT_FAVICON_BYTES, None)
    data.setdefault(DATA_ROOT_FAVICON_MTIME_NS, None)
    data.setdefault(DATA_APPLE_TOUCH_ICON_PATH, None)
    data.setdefault(DATA_APPLE_TOUCH_ICON_BYTES, None)
    data.setdefault(DATA_APPLE_TOUCH_ICON_MTIME_NS, None)
    data.setdefault(DATA_SPLASH_ICON_PATH, None)
    data.setdefault(DATA_SPLASH_ICON_BYTES, None)
    data.setdefault(DATA_SPLASH_ICON_MTIME_NS, None)
    data.setdefault(DATA_INDEX_ICONS, {})
    data.setdefault(DATA_INDEX_TITLE, None)
    data.setdefault(DATA_HEAD_PATCH, "")
    data.setdefault(DATA_SIDEBAR_PATCH, "")
    data.setdefault(DATA_AUTH_SOURCE_HTML, None)
    data.setdefault(DATA_AUTH_SOURCE_PATH, None)
    return data


def clear_index_template_cache(hass: HomeAssistant) -> None:
    """Clear and unpatch frontend IndexView template caches."""
    for resource in hass.http.app.router.resources():
        if not isinstance(resource, frontend.IndexView):
            continue

        cached_tpl = getattr(resource, "_template_cache", None)
        if cached_tpl is not None and hasattr(cached_tpl, "_favicon_original_render"):
            cached_tpl.render = getattr(cached_tpl, "_favicon_original_render")
        resource._template_cache = None  # noqa: SLF001

    if hasattr(frontend.IndexView, "_template_cache"):
        cls_tpl = getattr(frontend.IndexView, "_template_cache")
        if cls_tpl is not None and hasattr(cls_tpl, "_favicon_original_render"):
            cls_tpl.render = getattr(cls_tpl, "_favicon_original_render")
        frontend.IndexView._template_cache = None  # type: ignore[attr-defined]  # noqa: SLF001
