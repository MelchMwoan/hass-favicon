"""Hook orchestration for hass-favicon."""

from collections.abc import Callable, MutableMapping
import logging
import re
from typing import Any

from jinja2 import Template

from homeassistant.components import frontend
from homeassistant.core import HomeAssistant

from .branding import build_branding_head_patch, build_hide_ohf_logo_patch, build_sidebar_title_patch
from .const import CONF_HIDE_HELP_LINK, CONF_HIDE_OHF_LOGO, CONF_ICON_PATH, CONF_TITLE, DOMAIN
from .icons import find_icons
from .injection import (
    update_apple_touch_icon_injection,
    update_auth_injection,
    update_root_favicon_injection,
    update_splash_icon_injection,
)
from .routes import install_runtime_route_overrides, restore_runtime_route_overrides
from .runtime import (
    DATA_APPLE_TOUCH_ICON_BYTES,
    DATA_APPLE_TOUCH_ICON_MTIME_NS,
    DATA_APPLE_TOUCH_ICON_PATH,
    DATA_AUTH_HTML,
    DATA_AUTH_SOURCE_HTML,
    DATA_AUTH_SOURCE_PATH,
    DATA_HEAD_PATCH,
    DATA_INDEX_ICONS,
    DATA_INDEX_TITLE,
    DATA_INJECT_ENABLED,
    DATA_ROOT_FAVICON_BYTES,
    DATA_ROOT_FAVICON_MTIME_NS,
    DATA_ROOT_FAVICON_PATH,
    DATA_SIDEBAR_PATCH,
    DATA_SPLASH_ICON_BYTES,
    DATA_SPLASH_ICON_MTIME_NS,
    DATA_SPLASH_ICON_PATH,
    clear_index_template_cache,
    ensure_domain_data,
)

_LOGGER: logging.Logger = logging.getLogger(f"{__package__}.__init__")


async def apply_hooks(
    hass: HomeAssistant,
    config_data: MutableMapping[str, Any] | None = None,
) -> bool:
    """Apply hooks."""
    data = ensure_domain_data(hass)
    if config_data is None:
        config_data = data

    icons = await hass.loop.run_in_executor(
        None, find_icons, hass, config_data.get(CONF_ICON_PATH, None)
    )
    _LOGGER.debug("[apply_hooks] icons: %s", icons)
    title = config_data.get(CONF_TITLE, None)
    hide_ohf_logo = bool(config_data.get(CONF_HIDE_OHF_LOGO, False))
    data[DATA_INDEX_ICONS] = dict(icons)
    data[DATA_INDEX_TITLE] = title
    data[DATA_HEAD_PATCH] = build_branding_head_patch(title, icons)
    data[DATA_SIDEBAR_PATCH] = (
        build_sidebar_title_patch(title, str(icons.get("splash", ""))) if title else ""
    )

    install_runtime_route_overrides(hass)

    try:
        hide_help_link = config_data.get(CONF_HIDE_HELP_LINK, False)
        await update_auth_injection(hass, icons, title, hide_help_link)
    except Exception as e:  # noqa: BLE001
        _LOGGER.error("[apply_hooks] Failed to inject auth page: %s", e)

    try:
        update_root_favicon_injection(hass, icons)
    except Exception as e:  # noqa: BLE001
        _LOGGER.error("[apply_hooks] Failed to inject root favicon: %s", e)

    try:
        update_apple_touch_icon_injection(hass, icons)
    except Exception as e:  # noqa: BLE001
        _LOGGER.error("[apply_hooks] Failed to inject apple touch icon: %s", e)

    try:
        update_splash_icon_injection(hass, icons)
    except Exception as e:  # noqa: BLE001
        _LOGGER.error("[apply_hooks] Failed to inject splash icon: %s", e)

    data[DATA_INJECT_ENABLED] = True

    def _get_template(self) -> Template:
        tpl: Template = data["get_template"](self)
        if not hasattr(tpl, "_favicon_original_render"):
            setattr(tpl, "_favicon_original_render", tpl.render)
        render: Callable[..., str] = getattr(tpl, "_favicon_original_render")

        def new_render(*args, **kwargs) -> str:
            text: str = render(*args, **kwargs)
            current_icons: MutableMapping[str, Any] = data.get(DATA_INDEX_ICONS, {})
            current_title: str | None = data.get(DATA_INDEX_TITLE)
            _LOGGER.debug("[new_render] rendering template text (%d bytes)", len(text))
            if "favicon" in current_icons:
                fav_url = str(current_icons["favicon"]).replace("\\", "/")
                text = text.replace("/static/icons/favicon.ico", fav_url)
            if "apple" in current_icons:
                apple_url = str(current_icons["apple"]).replace("\\", "/")
                text = text.replace("/static/icons/favicon-apple-180x180.png", apple_url)
            head_patch = data.get(DATA_HEAD_PATCH, "")
            if head_patch:
                text = text.replace("<head>", f"<head>{head_patch}", 1)

            if current_title:
                text = text.replace("<title>Home Assistant</title>", f"<title>{current_title}</title>")
                text = re.sub(
                    r'<meta name="apple-mobile-web-app-title" content="[^"]*">',
                    f'<meta name="apple-mobile-web-app-title" content="{current_title}">',
                    text,
                )
                text = re.sub(
                    r'<meta name="application-name" content="[^"]*">',
                    f'<meta name="application-name" content="{current_title}">',
                    text,
                )
                text = text.replace(
                    "<body>",
                    f"<body>{data.get(DATA_SIDEBAR_PATCH, '')}",
                    1,
                )

            if "splash" in current_icons:
                splash_src = str(current_icons["splash"]).replace("\\", "/")
                _LOGGER.debug("[new_render] Checking for launch screen SVG to replace")
                text = re.sub(
                    r'(<div class="ha-launch-screen-spacer-top"></div>\s*)'
                    r'(<svg[^>]*viewBox="0 0 240 240"[^>]*>.*?</svg>)',
                    lambda m: f'{m.group(1)}<img src="{splash_src}" style="width: 50%; height: auto; object-fit: contain;">',
                    text,
                    flags=re.DOTALL,
                )
                text = text.replace("/static/icons/favicon-192x192.png", splash_src)
                text = text.replace("/static/images/home-assistant-logo-loading.svg", splash_src)

            if hide_ohf_logo:
                text = re.sub(r'<div class="ohf-logo">.*?</div>', "", text, flags=re.DOTALL)
                text = text.replace("</body>", f"{build_hide_ohf_logo_patch()}</body>", 1)

            return text

        tpl.render = new_render
        return tpl

    frontend.IndexView.get_template = _get_template
    clear_index_template_cache(hass)

    if "manifest" in icons:
        frontend.add_manifest_json_key("icons", icons["manifest"])
    else:
        frontend.add_manifest_json_key("icons", data["manifest_icons"].copy())

    if title:
        frontend.add_manifest_json_key("name", title)
        frontend.add_manifest_json_key("short_name", title)
    else:
        frontend.add_manifest_json_key("name", "Home Assistant")
        frontend.add_manifest_json_key("short_name", "Assistant")

    return True


def remove_hooks(hass: HomeAssistant) -> bool:
    """Remove hooks."""
    data = hass.data.get(DOMAIN)
    if not data:
        return True

    data[DATA_INJECT_ENABLED] = False
    data[DATA_AUTH_HTML] = None
    data[DATA_ROOT_FAVICON_PATH] = None
    data[DATA_ROOT_FAVICON_BYTES] = None
    data[DATA_ROOT_FAVICON_MTIME_NS] = None
    data[DATA_APPLE_TOUCH_ICON_PATH] = None
    data[DATA_APPLE_TOUCH_ICON_BYTES] = None
    data[DATA_APPLE_TOUCH_ICON_MTIME_NS] = None
    data[DATA_SPLASH_ICON_PATH] = None
    data[DATA_SPLASH_ICON_BYTES] = None
    data[DATA_SPLASH_ICON_MTIME_NS] = None
    data[DATA_INDEX_ICONS] = {}
    data[DATA_INDEX_TITLE] = None
    data[DATA_HEAD_PATCH] = ""
    data[DATA_SIDEBAR_PATCH] = ""
    data[DATA_AUTH_SOURCE_HTML] = None
    data[DATA_AUTH_SOURCE_PATH] = None

    frontend.IndexView.get_template = data["get_template"]
    clear_index_template_cache(hass)
    frontend.add_manifest_json_key("icons", data["manifest_icons"].copy())
    frontend.add_manifest_json_key("name", "Home Assistant")
    frontend.add_manifest_json_key("short_name", "Assistant")

    restore_runtime_route_overrides(hass)
    return True
