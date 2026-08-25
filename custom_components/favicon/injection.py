"""Auth and root favicon injection helpers for hass-favicon."""

from collections import deque
from collections.abc import MutableMapping
from functools import partial
import logging
from pathlib import Path
import re
from typing import Any

from aiofiles import open as async_open

from homeassistant.core import HomeAssistant

from .branding import build_auth_provider_patch, build_branding_head_patch, build_hide_ohf_logo_patch, build_hide_help_link_patch
from .routes import AUTH_PATH, get_original_route_handler
from .runtime import (
    DATA_APPLE_TOUCH_ICON_BYTES,
    DATA_APPLE_TOUCH_ICON_MTIME_NS,
    DATA_APPLE_TOUCH_ICON_PATH,
    DATA_AUTH_FRONTEND_PATH,
    DATA_AUTH_HTML,
    DATA_AUTH_SOURCE_HTML,
    DATA_AUTH_SOURCE_PATH,
    DATA_ROOT_FAVICON_BYTES,
    DATA_ROOT_FAVICON_MTIME_NS,
    DATA_ROOT_FAVICON_PATH,
    DATA_SPLASH_ICON_BYTES,
    DATA_SPLASH_ICON_MTIME_NS,
    DATA_SPLASH_ICON_PATH,
    ensure_domain_data,
)

_LOGGER: logging.Logger = logging.getLogger(f"{__package__}.__init__")


async def read_file(path: str) -> str:
    """Read a file from disk."""
    async with async_open(path, mode="r") as f:
        return await f.read()


def _existing_file_path(value: Any) -> str | None:
    """Return path string if value points to an existing file."""
    p: Path | None = None
    if isinstance(value, Path):
        p = value
    elif isinstance(value, str):
        p = Path(value)
    if p and p.is_file():
        return str(p)
    return None


def _extract_frontend_path(handler: Any) -> str | None:
    """Best-effort extraction of HTML file path from route handlers."""
    to_scan: list[Any] = []

    if isinstance(handler, partial):
        to_scan.extend(handler.args)
        to_scan.extend((handler.keywords or {}).values())
        handler = handler.func

    if callable(handler):
        to_scan.extend(getattr(handler, "__defaults__", ()) or ())
        to_scan.extend((getattr(handler, "__kwdefaults__", {}) or {}).values())
        for cell in (getattr(handler, "__closure__", None) or ()):
            try:
                to_scan.append(cell.cell_contents)
            except ValueError:
                continue

    # shallow recursive scan through common container types
    queue = deque(to_scan)
    while queue:
        value = queue.popleft()

        found = _existing_file_path(value)
        if found:
            return found

        if isinstance(value, dict):
            queue.extend(value.values())
        elif isinstance(value, (list, tuple, set)):
            queue.extend(value)

    return None


async def update_auth_injection(hass: HomeAssistant, icons: MutableMapping, title: str | None, hide_help_link: bool = False) -> None:
    """Build and store auth HTML used by route override."""
    data = ensure_domain_data(hass)

    frontend_path = data.get(DATA_AUTH_FRONTEND_PATH)
    if not frontend_path:
        handler = get_original_route_handler(hass, AUTH_PATH)
        if handler is not None:
            frontend_path = _extract_frontend_path(handler)
            data[DATA_AUTH_FRONTEND_PATH] = frontend_path

    if not frontend_path:
        _LOGGER.warning("[update_auth_injection] Could not find frontend path for /auth/authorize")
        data[DATA_AUTH_HTML] = None
        return

    source_html = data.get(DATA_AUTH_SOURCE_HTML)
    source_path = data.get(DATA_AUTH_SOURCE_PATH)
    if not isinstance(source_html, str) or source_path != frontend_path:
        source_html = await read_file(frontend_path)
        data[DATA_AUTH_SOURCE_HTML] = source_html
        data[DATA_AUTH_SOURCE_PATH] = frontend_path
        _LOGGER.debug("[update_auth_injection] Read auth page HTML (%d bytes)", len(source_html))

    html = source_html

    if "favicon" in icons:
        fav_url = str(icons["favicon"]).replace("\\", "/")
        html = html.replace("/static/icons/favicon.ico", fav_url)
    if "apple" in icons:
        apple_url = str(icons["apple"]).replace("\\", "/")
        html = html.replace("/static/icons/favicon-apple-180x180.png", apple_url)

    head_patch = build_branding_head_patch(title, icons)
    if head_patch:
        html = html.replace("<head>", f"<head>{head_patch}", 1)

    if "splash" in icons:
        splash_src = str(icons["splash"]).replace("\\", "/")
        html = html.replace("/static/images/home-assistant-logo-loading.svg", splash_src)
        html = html.replace("/static/icons/favicon-192x192.png", splash_src)
        html = re.sub(
            r'(<div class="ha-launch-screen-spacer-top"></div>\s*)'
            r'(<svg[^>]*viewBox="0 0 240 240"[^>]*>.*?</svg>)',
            lambda m: f'{m.group(1)}<img src="{splash_src}" style="width: 50%; height: auto; object-fit: contain;">',
            html,
            flags=re.DOTALL,
        )
        html = re.sub(
            r'<img[^>]*(?:alt="Home Assistant"|src="[^"]+")[^>]*(?:alt="Home Assistant"|src="[^"]+")[^>]*>',
            lambda m: re.sub(
                r'src="[^"]+"',
                f'src="{splash_src}" style="height: auto; max-height: 8vh; width: auto; max-width: 50%; object-fit: contain;"',
                m.group(0),
            ),
            html,
        )

    if title:
        html = html.replace("<title>Home Assistant</title>", f"<title>{title}</title>")
        html = re.sub(
            r'<meta name="apple-mobile-web-app-title" content="[^"]*">',
            f'<meta name="apple-mobile-web-app-title" content="{title}">',
            html,
        )
        html = re.sub(
            r'<meta name="application-name" content="[^"]*">',
            f'<meta name="application-name" content="{title}">',
            html,
        )
        html = html.replace("</body>", f"{build_auth_provider_patch(title)}</body>", 1)

    if hide_help_link:
        html = html.replace("</body>", f"{build_hide_help_link_patch()}</body>", 1)

    data[DATA_AUTH_HTML] = html
    _LOGGER.info("[update_auth_injection] Auth HTML updated")


def _extract_local_path(hass: HomeAssistant, favicon_url: str) -> Path | None:
    """Convert /local URL to file system path when possible."""
    if not favicon_url.startswith("/local/"):
        return None
    localpath_str: str = "www" + favicon_url[len("/local") :]
    file_path = Path(hass.config.path(localpath_str))
    if file_path.is_file():
        return file_path
    return None


def update_root_favicon_injection(hass: HomeAssistant, icons: MutableMapping) -> None:
    """Store root favicon file path used by route override."""
    data = ensure_domain_data(hass)
    favicon_url = icons.get("favicon")
    if not favicon_url:
        data[DATA_ROOT_FAVICON_PATH] = None
        data[DATA_ROOT_FAVICON_BYTES] = None
        data[DATA_ROOT_FAVICON_MTIME_NS] = None
        return

    favicon_url_str = str(favicon_url).replace("\\", "/")
    favicon_file_path = _extract_local_path(hass, favicon_url_str)
    if favicon_file_path is None:
        _LOGGER.warning("[update_root_favicon_injection] Invalid favicon path: %s", favicon_url_str)
        data[DATA_ROOT_FAVICON_PATH] = None
        data[DATA_ROOT_FAVICON_BYTES] = None
        data[DATA_ROOT_FAVICON_MTIME_NS] = None
        return

    if data.get(DATA_ROOT_FAVICON_PATH) != favicon_file_path:
        data[DATA_ROOT_FAVICON_BYTES] = None
        data[DATA_ROOT_FAVICON_MTIME_NS] = None

    data[DATA_ROOT_FAVICON_PATH] = favicon_file_path
    _LOGGER.info("[update_root_favicon_injection] Root favicon path updated")


def update_apple_touch_icon_injection(hass: HomeAssistant, icons: MutableMapping) -> None:
    """Store Apple touch icon file path used by route overrides."""
    data = ensure_domain_data(hass)
    apple_url = icons.get("apple") or icons.get("favicon")
    if not apple_url:
        data[DATA_APPLE_TOUCH_ICON_PATH] = None
        data[DATA_APPLE_TOUCH_ICON_BYTES] = None
        data[DATA_APPLE_TOUCH_ICON_MTIME_NS] = None
        return

    apple_url_str = str(apple_url).replace("\\", "/")
    apple_file_path = _extract_local_path(hass, apple_url_str)
    if apple_file_path is None:
        _LOGGER.warning("[update_apple_touch_icon_injection] Invalid apple icon path: %s", apple_url_str)
        data[DATA_APPLE_TOUCH_ICON_PATH] = None
        data[DATA_APPLE_TOUCH_ICON_BYTES] = None
        data[DATA_APPLE_TOUCH_ICON_MTIME_NS] = None
        return

    if data.get(DATA_APPLE_TOUCH_ICON_PATH) != apple_file_path:
        data[DATA_APPLE_TOUCH_ICON_BYTES] = None
        data[DATA_APPLE_TOUCH_ICON_MTIME_NS] = None

    data[DATA_APPLE_TOUCH_ICON_PATH] = apple_file_path
    _LOGGER.info("[update_apple_touch_icon_injection] Apple touch icon path updated")


def update_splash_icon_injection(hass: HomeAssistant, icons: MutableMapping) -> None:
    """Store splash / loading icon file path used by route override."""
    data = ensure_domain_data(hass)
    splash_url = icons.get("splash")
    if not splash_url:
        data[DATA_SPLASH_ICON_PATH] = None
        data[DATA_SPLASH_ICON_BYTES] = None
        data[DATA_SPLASH_ICON_MTIME_NS] = None
        return

    splash_url_str = str(splash_url).replace("\\", "/")
    splash_file_path = _extract_local_path(hass, splash_url_str)
    if splash_file_path is None:
        _LOGGER.warning("[update_splash_icon_injection] Invalid splash icon path: %s", splash_url_str)
        data[DATA_SPLASH_ICON_PATH] = None
        data[DATA_SPLASH_ICON_BYTES] = None
        data[DATA_SPLASH_ICON_MTIME_NS] = None
        return

    if data.get(DATA_SPLASH_ICON_PATH) != splash_file_path:
        data[DATA_SPLASH_ICON_BYTES] = None
        data[DATA_SPLASH_ICON_MTIME_NS] = None

    data[DATA_SPLASH_ICON_PATH] = splash_file_path
    _LOGGER.info("[update_splash_icon_injection] Splash icon path updated")
