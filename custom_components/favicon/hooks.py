"""Hook orchestration for hass-favicon."""

from collections.abc import Callable, MutableMapping
import logging
import re
from typing import Any

from jinja2 import Template

from homeassistant.components import frontend
from homeassistant.core import HomeAssistant

from .branding import build_branding_head_patch, build_hide_ohf_logo_patch, build_sidebar_title_patch
from .const import (
    CONF_HIDE_HELP_LINK,
    CONF_HIDE_OHF_LOGO,
    CONF_ICON_PATH,
    CONF_SKIP_AUTH_INJECTION,
    CONF_SPLASH_BACKGROUND_URL,
    CONF_SPLASH_BACKGROUND_URL_MOBILE,
    CONF_SPLASH_LOGO_BACKGROUND,
    CONF_TITLE,
    DOMAIN,
)
from .icons import find_icons
from .injection import update_apple_touch_icon_injection, update_auth_injection, update_root_favicon_injection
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
    head_patch = build_branding_head_patch(title, icons)

    # Splash background CSS: paint #ha-launch-screen with a wallpaper. Uses a
    # media query so mobile and desktop can have separate URLs. This is CSS-only
    # (no JavaScript, no user-agent detection) so it works identically in
    # browsers and the iOS/Android Companion apps.
    #
    # Breakpoint 600px is chosen deliberately:
    #   - All iPhones (portrait, max ~440px) fall below -> mobile URL
    #   - All iPads (portrait 768+px, landscape 1024+px) fall above -> desktop URL
    #   - All laptops/desktops fall above -> desktop URL
    #
    # Behaviour:
    #   - Both URLs empty        -> no <style> injected (backward compatible)
    #   - Only desktop URL       -> desktop URL used at all viewport sizes
    #   - Only mobile URL        -> mobile URL used at <=600px, nothing above
    #   - Both URLs              -> desktop above 600px, mobile at/below 600px
    splash_bg_desktop = str(config_data.get(CONF_SPLASH_BACKGROUND_URL, "") or "").strip()
    splash_bg_mobile = str(config_data.get(CONF_SPLASH_BACKGROUND_URL_MOBILE, "") or "").strip()
    if splash_bg_desktop or splash_bg_mobile:
        rules: list[str] = []
        # Fallback URL: whichever is set, prefer desktop for the base rule
        base_url = splash_bg_desktop or splash_bg_mobile
        if base_url:
            # Note: intentionally no `background-attachment: fixed` -- WKWebView
            # (iOS Companion app) has rendering glitches with fixed backgrounds.
            rules.append(
                "#ha-launch-screen{"
                f"background-image:url(\"{base_url}\") !important;"
                "background-size:cover !important;"
                "background-position:center !important;"
                "background-repeat:no-repeat !important;"
                "}"
            )
        # Mobile override only if a mobile-specific URL is set and it differs
        if splash_bg_mobile and splash_bg_mobile != splash_bg_desktop:
            rules.append(
                "@media (max-width: 600px){"
                "#ha-launch-screen{"
                f"background-image:url(\"{splash_bg_mobile}\") !important;"
                "}"
                "}"
            )
        # If only mobile URL was set, hide the wallpaper above 600px so tablets
        # and desktops stay default HA-white rather than showing the mobile
        # image scaled up
        if splash_bg_mobile and not splash_bg_desktop:
            rules.append(
                "@media (min-width: 601px){"
                "#ha-launch-screen{background-image:none !important;}"
                "}"
            )
        head_patch = head_patch + "<style>" + "".join(rules) + "</style>"
        _LOGGER.info(
            "[apply_hooks] Splash background injected (desktop=%r, mobile=%r)",
            splash_bg_desktop or None,
            splash_bg_mobile or None,
        )

    # Semi-transparent white pill behind splash logo for legibility over
    # busy wallpapers. Injected as a separate <style> block so it can be
    # toggled independently of the wallpaper URLs.
    splash_logo_bg = bool(config_data.get(CONF_SPLASH_LOGO_BACKGROUND, False))
    if splash_logo_bg:
        head_patch = head_patch + (
            "<style>"
            "#ha-launch-screen img{"
            "background-color:rgba(255,255,255,0.85) !important;"
            "border-radius:16px !important;"
            "padding:12px 20px !important;"
            "box-sizing:border-box !important;"
            "}"
            "</style>"
        )
        _LOGGER.info("[apply_hooks] Splash logo background pill enabled")

    data[DATA_HEAD_PATCH] = head_patch
    data[DATA_SIDEBAR_PATCH] = (
        build_sidebar_title_patch(title, str(icons.get("splash", ""))) if title else ""
    )

    skip_auth_injection = bool(config_data.get(CONF_SKIP_AUTH_INJECTION, False))
    install_runtime_route_overrides(hass, skip_auth=skip_auth_injection)

    if skip_auth_injection:
        _LOGGER.info("[apply_hooks] skip_auth_injection=True — /auth/authorize left to other integrations (e.g. OIDC)")
    else:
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
                    lambda m: f'{m.group(1)}<img src="{splash_src}" style="width: 50%; height: auto;">',
                    text,
                    flags=re.DOTALL,
                )
                text = text.replace("/static/icons/favicon-192x192.png", splash_src)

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
