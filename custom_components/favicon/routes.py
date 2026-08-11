"""Runtime route override handlers for hass-favicon."""

from collections.abc import Callable
from functools import partial
import inspect
import logging
from pathlib import Path
from typing import Any

from aiofiles import open as async_open
from aiohttp import web

from homeassistant.core import HomeAssistant

from .const import DOMAIN
from .runtime import (
    DATA_APPLE_TOUCH_ICON_BYTES,
    DATA_APPLE_TOUCH_ICON_MTIME_NS,
    DATA_APPLE_TOUCH_ICON_PATH,
    DATA_AUTH_HTML,
    DATA_INJECT_ENABLED,
    DATA_ROOT_FAVICON_BYTES,
    DATA_ROOT_FAVICON_MTIME_NS,
    DATA_ROOT_FAVICON_PATH,
    DATA_ROUTE_OVERRIDES,
    ensure_domain_data,
)

_LOGGER: logging.Logger = logging.getLogger(f"{__package__}.__init__")

AUTH_PATH = "/auth/authorize"
FAVICON_PATH = "/favicon.ico"
APPLE_TOUCH_ICON_PATHS = (
    "/apple-touch-icon.png",
    "/apple-touch-icon-precomposed.png",
    "/apple-touch-icon-180x180.png",
    "/apple-touch-icon-180x180-precomposed.png",
    "/static/icons/favicon-apple-180x180.png",
)


async def _call_handler(handler: Callable[..., Any], request: web.Request) -> web.StreamResponse:
    """Call route handler and await when needed."""
    result = handler(request)
    if inspect.isawaitable(result):
        result = await result
    return result


def find_get_route(hass: HomeAssistant, path: str) -> Any | None:
    """Find GET route object by canonical path."""
    for resource in hass.http.app.router.resources():
        if resource.canonical != path:
            continue
        return next((route for route in resource if route.method == "GET"), None)
    return None


def get_original_route_handler(hass: HomeAssistant, path: str) -> Callable[..., Any] | None:
    """Get original route handler if override exists."""
    data = ensure_domain_data(hass)
    override = data[DATA_ROUTE_OVERRIDES].get(path)
    if override:
        return override["original_handler"]

    route = find_get_route(hass, path)
    if route is None:
        return None
    return route.handler


async def auth_route_handler(hass: HomeAssistant, request: web.Request) -> web.StreamResponse:
    """Serve injected auth page while integration is active, otherwise passthrough."""
    data = ensure_domain_data(hass)
    auth_html = data.get(DATA_AUTH_HTML)
    if data.get(DATA_INJECT_ENABLED) and auth_html:
        return web.Response(text=auth_html, content_type="text/html")

    original = get_original_route_handler(hass, AUTH_PATH)
    if original is None:
        return web.Response(status=404)
    return await _call_handler(original, request)


async def root_favicon_route_handler(hass: HomeAssistant, request: web.Request) -> web.StreamResponse:
    """Serve injected /favicon.ico while integration is active, otherwise passthrough."""
    data = ensure_domain_data(hass)
    icon_path = data.get(DATA_ROOT_FAVICON_PATH)
    if data.get(DATA_INJECT_ENABLED) and isinstance(icon_path, Path) and icon_path.is_file():
        mtime_ns = icon_path.stat().st_mtime_ns
        cached_mtime_ns = data.get(DATA_ROOT_FAVICON_MTIME_NS)
        body = data.get(DATA_ROOT_FAVICON_BYTES)

        if not isinstance(body, bytes) or cached_mtime_ns != mtime_ns:
            async with async_open(icon_path, mode="rb") as f:
                body = await f.read()
            data[DATA_ROOT_FAVICON_BYTES] = body
            data[DATA_ROOT_FAVICON_MTIME_NS] = mtime_ns

        return web.Response(
            body=body,
            content_type="image/x-icon",
            headers={
                "Cache-Control": "no-store, no-cache, must-revalidate, max-age=0",
                "Pragma": "no-cache",
                "Expires": "0",
            },
        )

    original = get_original_route_handler(hass, FAVICON_PATH)
    if original is None:
        return web.Response(status=404)
    return await _call_handler(original, request)


async def apple_touch_icon_route_handler(hass: HomeAssistant, request: web.Request) -> web.StreamResponse:
    """Serve injected Apple touch icon while integration is active, otherwise passthrough."""
    data = ensure_domain_data(hass)
    icon_path = data.get(DATA_APPLE_TOUCH_ICON_PATH) or data.get(DATA_ROOT_FAVICON_PATH)
    if data.get(DATA_INJECT_ENABLED) and isinstance(icon_path, Path) and icon_path.is_file():
        mtime_ns = icon_path.stat().st_mtime_ns
        cached_mtime_ns = data.get(DATA_APPLE_TOUCH_ICON_MTIME_NS)
        body = data.get(DATA_APPLE_TOUCH_ICON_BYTES)

        if not isinstance(body, bytes) or cached_mtime_ns != mtime_ns:
            async with async_open(icon_path, mode="rb") as f:
                body = await f.read()
            data[DATA_APPLE_TOUCH_ICON_BYTES] = body
            data[DATA_APPLE_TOUCH_ICON_MTIME_NS] = mtime_ns

        content_type = "image/x-icon" if icon_path.suffix.lower() == ".ico" else "image/png"
        return web.Response(
            body=body,
            content_type=content_type,
            headers={
                "Cache-Control": "no-store, no-cache, must-revalidate, max-age=0",
                "Pragma": "no-cache",
                "Expires": "0",
            },
        )

    original = get_original_route_handler(hass, request.path)
    if original is None:
        return web.Response(status=404)
    return await _call_handler(original, request)


def install_route_override(
    hass: HomeAssistant,
    path: str,
    replacement_handler: Callable[..., Any],
) -> bool:
    """Patch or register a route handler in-place with restorable original state."""
    data = ensure_domain_data(hass)
    overrides = data[DATA_ROUTE_OVERRIDES]
    if path in overrides:
        return True

    route = find_get_route(hass, path)
    if route is not None:
        overrides[path] = {
            "route": route,
            "original_handler": route.handler,
            "added": False,
        }
        route._handler = replacement_handler  # noqa: SLF001
        return True

    try:
        new_route = hass.http.app.router.add_get(path, replacement_handler)
        overrides[path] = {
            "route": new_route,
            "original_handler": None,
            "added": True,
        }
        return True
    except Exception as e:  # noqa: BLE001
        _LOGGER.debug("[install_route_override] Failed to add route for %s: %s", path, e)
        return False


def install_runtime_route_overrides(hass: HomeAssistant, skip_auth: bool = False) -> None:
    """Install reversible auth/favicon route overrides once.

    If ``skip_auth`` is True the /auth/authorize handler is left untouched, which
    is required when another integration (e.g. an OIDC auth provider) has claimed
    that route and must handle its own redirect flow.
    """
    if skip_auth:
        _LOGGER.info("[install_runtime_route_overrides] Skipping /auth/authorize override (skip_auth_injection=True)")
    else:
        install_route_override(hass, AUTH_PATH, partial(auth_route_handler, hass))
    install_route_override(hass, FAVICON_PATH, partial(root_favicon_route_handler, hass))
    for apple_path in APPLE_TOUCH_ICON_PATHS:
        install_route_override(hass, apple_path, partial(apple_touch_icon_route_handler, hass))


def restore_runtime_route_overrides(hass: HomeAssistant) -> None:
    """Restore original route handlers and clear override state."""
    data = hass.data.get(DOMAIN)
    if not data:
        return

    overrides = data.get(DATA_ROUTE_OVERRIDES, {})
    for path, override in list(overrides.items()):
        route = override.get("route")
        original_handler = override.get("original_handler")
        is_added = override.get("added", False)
        if is_added:
            continue
        if route is None or original_handler is None:
            continue
        route._handler = original_handler  # noqa: SLF001
        _LOGGER.debug("[_restore_runtime_route_overrides] Restored original handler for %s", path)
    overrides.clear()
