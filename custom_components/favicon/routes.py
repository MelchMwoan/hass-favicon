"""Runtime route overrides for root favicon, Apple touch icons, and loading logo."""

from __future__ import annotations

from collections.abc import Callable, MutableMapping
from functools import partial
import inspect
import logging
from pathlib import Path
from typing import Any

from aiofiles import open as async_open
from aiohttp import web

from homeassistant.core import HomeAssistant

from .const import DOMAIN

_LOGGER: logging.Logger = logging.getLogger(f"{__package__}.routes")

DATA_ROUTE_OVERRIDES = "route_overrides"
DATA_INJECT_ENABLED = "inject_enabled"
DATA_ICON_FILES = (
    "icon_files"  # key -> {"path": Path, "bytes": bytes | None, "mtime_ns": int | None}
)

FAVICON_PATH = "/favicon.ico"
LOADING_LOGO_PATH = "/static/images/home-assistant-logo-loading.svg"
APPLE_TOUCH_ICON_PATHS = (
    "/apple-touch-icon.png",
    "/apple-touch-icon-precomposed.png",
    "/apple-touch-icon-180x180.png",
    "/apple-touch-icon-180x180-precomposed.png",
    "/static/icons/favicon-apple-180x180.png",
)


def _get_image_content_type(path: Path) -> str:
    """Determine content type from file suffix."""
    suffix = path.suffix.lower()
    if suffix == ".ico":
        return "image/x-icon"
    if suffix == ".svg":
        return "image/svg+xml"
    if suffix in (".jpg", ".jpeg"):
        return "image/jpeg"
    if suffix == ".webp":
        return "image/webp"
    return "image/png"


def _resolve_local_path(hass: HomeAssistant, url: str | None) -> Path | None:
    if not url or not str(url).startswith("/local/"):
        return None
    file_path = Path(hass.config.path("www" + str(url)[len("/local") :]))
    return file_path if file_path.is_file() else None


def update_route_icon_paths(
    hass: HomeAssistant, icons: MutableMapping[str, Any]
) -> None:
    """Resolve and store local file paths for root icon route overrides (run in executor)."""
    data = hass.data.setdefault(DOMAIN, {})
    icon_files: dict[str, dict[str, Any]] = data.setdefault(DATA_ICON_FILES, {})

    mapping = {
        "favicon": icons.get("favicon"),
        "apple": icons.get("apple") or icons.get("favicon"),
        "splash": icons.get("splash"),
    }
    for key, raw_url in mapping.items():
        resolved = _resolve_local_path(
            hass, str(raw_url).replace("\\", "/") if raw_url else None
        )
        if resolved is None:
            icon_files.pop(key, None)
            continue
        existing = icon_files.get(key)
        if not existing or existing.get("path") != resolved:
            icon_files[key] = {"path": resolved, "bytes": None, "mtime_ns": None}


def _find_get_route(hass: HomeAssistant, path: str) -> Any | None:
    for resource in hass.http.app.router.resources():
        if resource.canonical != path:
            continue
        return next((route for route in resource if route.method == "GET"), None)
    return None


async def _serve_icon_or_passthrough(
    hass: HomeAssistant,
    request: web.Request,
    icon_key: str,
    fallback_path: str,
    force_content_type: str | None = None,
) -> web.StreamResponse:
    data = hass.data.get(DOMAIN, {})
    entry = data.get(DATA_ICON_FILES, {}).get(icon_key)
    icon_path = entry.get("path") if isinstance(entry, dict) else None

    if (
        data.get(DATA_INJECT_ENABLED)
        and isinstance(icon_path, Path)
        and icon_path.is_file()
    ):
        mtime_ns = icon_path.stat().st_mtime_ns
        body = entry.get("bytes")
        if not isinstance(body, bytes) or entry.get("mtime_ns") != mtime_ns:
            async with async_open(icon_path, mode="rb") as f:
                body = await f.read()
            entry["bytes"] = body
            entry["mtime_ns"] = mtime_ns

        etag = f'"{mtime_ns:x}-{len(body):x}"'
        if request.headers.get("If-None-Match") == etag:
            return web.Response(
                status=304,
                headers={
                    "ETag": etag,
                    "Cache-Control": "no-cache",
                },
            )

        return web.Response(
            body=body,
            content_type=force_content_type or _get_image_content_type(icon_path),
            headers={
                "ETag": etag,
                "Cache-Control": "no-cache",
            },
        )

    override = data.get(DATA_ROUTE_OVERRIDES, {}).get(fallback_path)
    original = override["original_handler"] if override else None
    if original is None:
        return web.Response(status=404)
    result = original(request)
    return await result if inspect.isawaitable(result) else result


async def root_favicon_route_handler(
    hass: HomeAssistant, request: web.Request
) -> web.StreamResponse:
    return await _serve_icon_or_passthrough(
        hass, request, "favicon", FAVICON_PATH, "image/x-icon"
    )


async def apple_touch_icon_route_handler(
    hass: HomeAssistant, request: web.Request
) -> web.StreamResponse:
    return await _serve_icon_or_passthrough(hass, request, "apple", request.path)


async def loading_logo_route_handler(
    hass: HomeAssistant, request: web.Request
) -> web.StreamResponse:
    return await _serve_icon_or_passthrough(hass, request, "splash", LOADING_LOGO_PATH)


def _install_route_override(
    hass: HomeAssistant,
    path: str,
    replacement_handler: Callable[..., Any],
) -> None:
    overrides = hass.data.setdefault(DOMAIN, {}).setdefault(DATA_ROUTE_OVERRIDES, {})
    if path in overrides:
        return

    route = _find_get_route(hass, path)
    if route is not None:
        overrides[path] = {
            "route": route,
            "original_handler": route.handler,
            "added": False,
        }
        route._handler = replacement_handler  # noqa: SLF001
        return

    try:
        new_route = hass.http.app.router.add_get(path, replacement_handler)
        overrides[path] = {"route": new_route, "original_handler": None, "added": True}
    except Exception as err:  # noqa: BLE001
        _LOGGER.debug("Failed to add route for %s: %s", path, err)


def install_runtime_route_overrides(hass: HomeAssistant) -> None:
    """Install reversible root icon routes (never touches /auth/authorize)."""
    _install_route_override(
        hass, FAVICON_PATH, partial(root_favicon_route_handler, hass)
    )
    for apple_path in APPLE_TOUCH_ICON_PATHS:
        _install_route_override(
            hass, apple_path, partial(apple_touch_icon_route_handler, hass)
        )
    _install_route_override(
        hass, LOADING_LOGO_PATH, partial(loading_logo_route_handler, hass)
    )


def restore_runtime_route_overrides(hass: HomeAssistant) -> None:
    """Restore original route handlers and clear override state."""
    data = hass.data.get(DOMAIN)
    if not data:
        return

    overrides = data.get(DATA_ROUTE_OVERRIDES, {})
    for override in list(overrides.values()):
        if override.get("added"):
            continue
        route = override.get("route")
        original = override.get("original_handler")
        if route is not None and original is not None:
            route._handler = original  # noqa: SLF001
    overrides.clear()
    data.get(DATA_ICON_FILES, {}).clear()
