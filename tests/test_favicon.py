"""Unit tests for hass-favicon icon discovery and injection with mocks."""

from pathlib import Path
import sys
tempfile = __import__("tempfile")
import unittest
from unittest.mock import AsyncMock, MagicMock, patch

# Mock homeassistant and third-party modules if not installed in local environment
for mod in [
    "homeassistant",
    "homeassistant.components",
    "homeassistant.components.frontend",
    "homeassistant.core",
    "homeassistant.config_entries",
    "homeassistant.helpers",
    "homeassistant.helpers.typing",
    "homeassistant.helpers.config_validation",
    "jinja2",
    "aiofiles",
    "aiohttp",
]:
    if mod not in sys.modules:
        m = MagicMock()
        sys.modules[mod] = m

sys.modules["homeassistant.components.frontend"].MANIFEST_JSON = {"icons": []}
sys.modules["homeassistant.components.frontend"].IndexView = MagicMock()

from custom_components.favicon.const import DOMAIN
from custom_components.favicon.branding import build_branding_head_patch
from custom_components.favicon.icons import find_icons
from custom_components.favicon.injection import update_auth_injection, update_splash_icon_injection
from custom_components.favicon.routes import APPLE_TOUCH_ICON_PATHS, LOADING_LOGO_PATH, _get_image_content_type
from custom_components.favicon.runtime import (
    DATA_AUTH_FRONTEND_PATH,
    DATA_AUTH_HTML,
    DATA_AUTH_SOURCE_HTML,
    DATA_AUTH_SOURCE_PATH,
    DATA_INJECT_ENABLED,
    DATA_SPLASH_ICON_PATH,
    ensure_domain_data,
)


class TestFavicon(unittest.TestCase):
    """Test hass-favicon icon discovery and constants."""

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
            mock_hass.config.path.side_effect = lambda rel: str(tmp_path / rel)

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
            mock_hass.config.path.side_effect = lambda rel: str(tmp_path / rel)

            icons = find_icons(mock_hass, "/local/favicons/")

            self.assertEqual(icons.get("apple"), "/local/favicons/favicon-192x192.png")

    def test_apple_touch_icon_paths_constant(self):
        """Test expected root and static route paths for iOS icon requests."""
        self.assertIn("/apple-touch-icon.png", APPLE_TOUCH_ICON_PATHS)
        self.assertIn("/apple-touch-icon-precomposed.png", APPLE_TOUCH_ICON_PATHS)
        self.assertIn("/apple-touch-icon-180x180.png", APPLE_TOUCH_ICON_PATHS)
        self.assertIn("/static/icons/favicon-apple-180x180.png", APPLE_TOUCH_ICON_PATHS)

    def test_loading_logo_path_constant(self):
        """Test loading screen SVG path constant."""
        self.assertEqual(LOADING_LOGO_PATH, "/static/images/home-assistant-logo-loading.svg")

    def test_get_image_content_type(self):
        """Test content type detection by file suffix."""
        self.assertEqual(_get_image_content_type(Path("icon.svg")), "image/svg+xml")
        self.assertEqual(_get_image_content_type(Path("icon.ico")), "image/x-icon")
        self.assertEqual(_get_image_content_type(Path("icon.png")), "image/png")
        self.assertEqual(_get_image_content_type(Path("icon.jpg")), "image/jpeg")
        self.assertEqual(_get_image_content_type(Path("icon.jpeg")), "image/jpeg")
        self.assertEqual(_get_image_content_type(Path("icon.webp")), "image/webp")

    def test_update_splash_icon_injection(self):
        """Test storing splash icon file path in domain data."""
        with tempfile.TemporaryDirectory() as tmp_dir:
            tmp_path = Path(tmp_dir)
            www_dir = tmp_path / "www" / "favicons"
            www_dir.mkdir(parents=True)
            splash_file = www_dir / "favicon-splash-custom.png"
            splash_file.write_bytes(b"splash")

            mock_hass = MagicMock()
            mock_hass.data = {}
            mock_hass.config.path.side_effect = lambda rel: str(tmp_path / rel)

            icons = {"splash": "/local/favicons/favicon-splash-custom.png"}
            update_splash_icon_injection(mock_hass, icons)

            data = mock_hass.data[DOMAIN]
            self.assertEqual(data[DATA_SPLASH_ICON_PATH], splash_file)

    def test_loading_logo_route_handler(self):
        """Test loading logo route override serving injected splash bytes."""
        import asyncio
        from unittest.mock import AsyncMock, patch

        with tempfile.TemporaryDirectory() as tmp_dir:
            tmp_path = Path(tmp_dir)
            splash_file = tmp_path / "splash.svg"
            splash_bytes = b"<svg>custom</svg>"
            splash_file.write_bytes(splash_bytes)

            mock_hass = MagicMock()
            mock_hass.data = {
                DOMAIN: {
                    DATA_INJECT_ENABLED: True,
                    DATA_SPLASH_ICON_PATH: splash_file,
                }
            }

            with patch("custom_components.favicon.routes.web.Response") as mock_response, \
                 patch("custom_components.favicon.routes.async_open") as mock_async_open:
                mock_file = MagicMock()
                mock_file.read = AsyncMock(return_value=splash_bytes)
                mock_async_open.return_value.__aenter__.return_value = mock_file

                from custom_components.favicon.routes import loading_logo_route_handler
                mock_request = MagicMock()
                asyncio.run(loading_logo_route_handler(mock_hass, mock_request))
                mock_response.assert_called_once()
                _, kwargs = mock_response.call_args
                self.assertEqual(kwargs.get("body"), splash_bytes)
                self.assertEqual(kwargs.get("content_type"), "image/svg+xml")

    def test_build_branding_head_patch_covers_offline_ui(self):
        """Test head patch includes offline/cached UI branding hooks."""
        patch = build_branding_head_patch(
            "My Home",
            {
                "favicon": "/local/favicons/favicon.ico",
                "apple": "/local/favicons/apple.png",
                "splash": "/local/favicons/splash.png",
            },
        )

        self.assertIn("const splashHref =", patch)
        self.assertIn("home-assistant-logo-loading.svg", patch)
        self.assertIn("NodeFilter.SHOW_TEXT", patch)
        self.assertIn("home[\\s\\u00a0]+assistant", patch)
        self.assertIn("replaceHassName", patch)

if __name__ == "__main__":
    unittest.main()

