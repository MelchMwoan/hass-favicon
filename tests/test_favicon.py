"""Unit tests for hass-favicon icon discovery, direct source patching, and routes."""

import asyncio
import gzip
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import AsyncMock, MagicMock, patch

# Mock homeassistant and third-party modules if not installed in local environment
for mod in [
    "homeassistant",
    "homeassistant.components",
    "homeassistant.components.frontend",
    "homeassistant.const",
    "homeassistant.core",
    "homeassistant.config_entries",
    "homeassistant.helpers",
    "homeassistant.helpers.typing",
    "homeassistant.helpers.config_validation",
    "aiofiles",
    "aiohttp",
]:
    if mod not in sys.modules:
        sys.modules[mod] = MagicMock()

sys.modules["homeassistant.components.frontend"].MANIFEST_JSON = {"icons": []}
sys.modules["homeassistant.components.frontend"].IndexView = MagicMock()

from custom_components.favicon.const import DOMAIN
from custom_components.favicon.icons import find_icons
from custom_components.favicon.patcher import (
    apply_source_patches,
    restore_source_patches,
)
from custom_components.favicon.routes import (
    APPLE_TOUCH_ICON_PATHS,
    DATA_ICON_FILES,
    DATA_INJECT_ENABLED,
    LOADING_LOGO_PATH,
    _get_image_content_type,
    loading_logo_route_handler,
    update_route_icon_paths,
)


class TestFavicon(unittest.TestCase):
    """Test hass-favicon icon discovery, source patching, backups, and routes."""

    def test_find_icons_apple_matching(self):
        """Test matching of apple icon and manifest formatting."""
        with tempfile.TemporaryDirectory() as tmp_dir:
            tmp_path = Path(tmp_dir)
            www_dir = tmp_path / "www" / "favicons"
            www_dir.mkdir(parents=True)

            (www_dir / "favicon.ico").write_bytes(b"ico")
            (www_dir / "favicon-180x180.png").write_bytes(b"apple")
            (www_dir / "favicon-192x192.png").write_bytes(b"192")

            mock_hass = MagicMock()
            mock_hass.config.path.side_effect = lambda *parts: str(
                tmp_path.joinpath(*parts)
            )

            icons = find_icons(mock_hass, "/local/favicons/")

            self.assertEqual(icons.get("favicon"), "/local/favicons/favicon.ico")
            self.assertEqual(icons.get("apple"), "/local/favicons/favicon-180x180.png")
            self.assertIn("manifest", icons)

            manifest_srcs = [item["src"] for item in icons["manifest"]]
            self.assertIn("/local/favicons/favicon-192x192.png", manifest_srcs)
            self.assertIn("/local/favicons/favicon-180x180.png", manifest_srcs)

    def test_find_icons_fallback(self):
        """Test apple icon fallback to 192x192 when no apple-specific icon is present."""
        with tempfile.TemporaryDirectory() as tmp_dir:
            tmp_path = Path(tmp_dir)
            www_dir = tmp_path / "www" / "favicons"
            www_dir.mkdir(parents=True)

            (www_dir / "favicon.ico").write_bytes(b"ico")
            (www_dir / "favicon-192x192.png").write_bytes(b"192")

            mock_hass = MagicMock()
            mock_hass.config.path.side_effect = lambda *parts: str(
                tmp_path.joinpath(*parts)
            )

            icons = find_icons(mock_hass, "/local/favicons/")
            self.assertEqual(icons.get("apple"), "/local/favicons/favicon-192x192.png")

    def test_constants_and_mime_types(self):
        """Test expected route constants and MIME type detection."""
        self.assertIn("/apple-touch-icon.png", APPLE_TOUCH_ICON_PATHS)
        self.assertEqual(
            LOADING_LOGO_PATH, "/static/images/home-assistant-logo-loading.svg"
        )
        self.assertEqual(_get_image_content_type(Path("icon.svg")), "image/svg+xml")
        self.assertEqual(_get_image_content_type(Path("icon.ico")), "image/x-icon")
        self.assertEqual(_get_image_content_type(Path("icon.png")), "image/png")

    def test_route_icon_paths_and_loading_logo_route(self):
        """Test storing splash icon path and serving it via loading logo route."""
        with tempfile.TemporaryDirectory() as tmp_dir:
            tmp_path = Path(tmp_dir)
            www_dir = tmp_path / "www" / "favicons"
            www_dir.mkdir(parents=True)
            splash_file = www_dir / "favicon-splash-custom.svg"
            splash_bytes = b"<svg>custom</svg>"
            splash_file.write_bytes(splash_bytes)

            mock_hass = MagicMock()
            mock_hass.data = {}
            mock_hass.config.path.side_effect = lambda *parts: str(
                tmp_path.joinpath(*parts)
            )

            update_route_icon_paths(
                mock_hass, {"splash": "/local/favicons/favicon-splash-custom.svg"}
            )
            self.assertEqual(
                mock_hass.data[DOMAIN][DATA_ICON_FILES]["splash"]["path"], splash_file
            )

            mock_hass.data[DOMAIN][DATA_INJECT_ENABLED] = True
            with (
                patch("custom_components.favicon.routes.web.Response") as mock_response,
                patch("custom_components.favicon.routes.async_open") as mock_async_open,
            ):
                mock_file = MagicMock()
                mock_file.read = AsyncMock(return_value=splash_bytes)
                mock_async_open.return_value.__aenter__.return_value = mock_file

                asyncio.run(loading_logo_route_handler(mock_hass, MagicMock()))
                mock_response.assert_called_once()
                _, kwargs = mock_response.call_args
                self.assertEqual(kwargs.get("body"), splash_bytes)
                self.assertEqual(kwargs.get("content_type"), "image/svg+xml")

    def test_direct_source_patching_and_full_restore(self):
        """Test direct source patching of hass_frontend + auth_oidc, backups, .gz/.br sync, and restore."""
        with tempfile.TemporaryDirectory() as tmp_dir:
            root = Path(tmp_dir)
            config_dir = root / "config"
            www_dir = config_dir / "www" / "favicons"
            www_dir.mkdir(parents=True)

            (www_dir / "favicon.ico").write_bytes(b"CUSTOM_ICO")
            (www_dir / "favicon-192x192.png").write_bytes(b"CUSTOM_192")
            (www_dir / "favicon-splash-logo.png").write_bytes(b"CUSTOM_SPLASH")

            fe = root / "hass_frontend"
            (fe / "static" / "icons").mkdir(parents=True)
            (fe / "static" / "translations").mkdir(parents=True)
            (fe / "frontend_latest").mkdir(parents=True)

            orig_index = (
                "<!DOCTYPE html><html><head><title>Home Assistant</title>"
                '<link rel="icon" href="/static/icons/favicon.ico"></head>'
                '<body><img class="ha-logo" src="/static/images/home-assistant-logo-loading.svg" alt="Home Assistant">'
                '<div class="ohf-logo">OHF</div>'
                '<script>e.textContent="Could not load Home Assistant."</script></body></html>'
            )
            orig_auth = (
                "<!DOCTYPE html><html><head><title>Home Assistant</title>"
                '<link rel="icon" href="/static/icons/favicon.ico">'
                "<style>.header img{height:56px;width:56px}</style></head>"
                '<body><div class="header"><img src="/static/icons/favicon-192x192.png" alt="Home Assistant"></div></body></html>'
            )
            orig_tr = json.dumps(
                {
                    "ui.panel.login": "Sign in to Home Assistant",
                    "ui.help_url": "https://www.home-assistant.io/docs/",
                }
            )
            orig_app_js = (
                '(e=>{document.title=e?`${e} – Home Assistant`:"Home Assistant"})(e);'
                'fetch(`/static/translations/${e}`,{credentials:"same-origin"});'
                'r.j="59509",r.u=e=>(({33921:"recorder-worklet"}[e]||e)+"."+{29619:"12345678"}[e]+".js"),r.o=1'
            )
            orig_sidebar_js = (
                "const s=`:host([expanded]) .title{opacity:1;max-width:100%;transition-delay:0s,80ms}`;\n"
                'class HaSidebar{constructor(){this.sidebarTitle="Home Assistant"}}'
            )

            (fe / "index.html").write_text(orig_index, encoding="utf-8")
            (fe / "authorize.html").write_text(orig_auth, encoding="utf-8")
            (fe / "authorize.html.gz").write_bytes(
                gzip.compress(orig_auth.encode("utf-8"))
            )
            (fe / "authorize.html.br").write_bytes(b"STALE_BROTLI")
            (fe / "static" / "icons" / "favicon.ico").write_bytes(b"ORIG_ICO")
            (fe / "static" / "icons" / "favicon-192x192.png").write_bytes(b"ORIG_192")
            (fe / "static" / "translations" / "en-abc123.json").write_text(
                orig_tr, encoding="utf-8"
            )
            (fe / "frontend_latest" / "app.12345678.js").write_text(
                orig_app_js, encoding="utf-8"
            )
            (fe / "frontend_latest" / "29619.12345678.js").write_text(
                orig_sidebar_js, encoding="utf-8"
            )

            oidc = config_dir / "custom_components" / "auth_oidc"
            (oidc / "brand").mkdir(parents=True)
            (oidc / "views" / "templates").mkdir(parents=True)
            (oidc / "views" / "translations").mkdir(parents=True)

            orig_oidc_base = (
                '<head><link rel="icon" href="/static/icons/favicon.ico" /></head>'
                '<body><img src="{{ \'/static/auth_oidc/icon.png\' | static_url }}" alt="" class="h-14 w-14">'
                '<a href="{{ help_url }}" target="_blank">{{ t(\'base.help\') }}</a></body>'
            )
            orig_oidc_tr = json.dumps(
                {"welcome": {"title": "OIDC Login - Home Assistant"}}
            )
            (oidc / "brand" / "icon.png").write_bytes(b"ORIG_OIDC_ICON")
            (oidc / "views" / "templates" / "base.html").write_text(
                orig_oidc_base, encoding="utf-8"
            )
            (oidc / "views" / "translations" / "en.json").write_text(
                orig_oidc_tr, encoding="utf-8"
            )

            mock_hass = MagicMock()
            mock_hass.config.path.side_effect = lambda *parts: str(
                config_dir.joinpath(*parts)
            )

            icons = find_icons(mock_hass, "/local/favicons/")
            stats = apply_source_patches(
                mock_hass,
                icons,
                title="Ludero EMS",
                hide_ohf_logo=True,
                hide_help_link=True,
                frontend_dir=fe,
                oidc_dir=oidc,
            )

            self.assertGreater(stats["frontend_files"], 0)
            self.assertEqual(stats["bundles"], 2)
            self.assertEqual(stats["translations"], 1)
            self.assertGreater(stats["oidc_files"], 0)
            self.assertFalse(stats["skipped"])

            # Verify native JS bundles patched
            self.assertIn(
                ' – Ludero EMS`:"Ludero EMS"',
                (fe / "frontend_latest" / "app.12345678.js").read_text(
                    encoding="utf-8"
                ),
            )
            patched_sidebar = (fe / "frontend_latest" / "29619.12345678.js").read_text(
                encoding="utf-8"
            )
            self.assertIn('this.sidebarTitle="Ludero EMS"', patched_sidebar)
            self.assertIn(":host([expanded]) .title::after", patched_sidebar)

            # Verify fast fingerprint skip on repeat call
            repeat_stats = apply_source_patches(
                mock_hass,
                icons,
                title="Ludero EMS",
                hide_ohf_logo=True,
                hide_help_link=True,
                frontend_dir=fe,
                oidc_dir=oidc,
            )
            self.assertTrue(repeat_stats["skipped"])

            # Verify full byte-for-byte restore
            restored = restore_source_patches(mock_hass)
            self.assertGreater(restored, 0)
            self.assertEqual(
                (fe / "index.html").read_text(encoding="utf-8"), orig_index
            )
            self.assertEqual(
                (fe / "authorize.html").read_text(encoding="utf-8"), orig_auth
            )
            self.assertEqual((fe / "authorize.html.br").read_bytes(), b"STALE_BROTLI")
            self.assertEqual(
                (fe / "frontend_latest" / "app.12345678.js").read_text(
                    encoding="utf-8"
                ),
                orig_app_js,
            )
            self.assertEqual(
                (fe / "frontend_latest" / "29619.12345678.js").read_text(
                    encoding="utf-8"
                ),
                orig_sidebar_js,
            )
            self.assertEqual(
                (oidc / "brand" / "icon.png").read_bytes(), b"ORIG_OIDC_ICON"
            )
            self.assertEqual(
                (oidc / "views" / "templates" / "base.html").read_text(
                    encoding="utf-8"
                ),
                orig_oidc_base,
            )


if __name__ == "__main__":
    unittest.main()
