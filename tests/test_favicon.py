"""Unit tests for hass-favicon icon discovery and injection with mocks."""

from pathlib import Path
import sys
tempfile = __import__("tempfile")
import unittest
from unittest.mock import MagicMock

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

from custom_components.favicon.icons import find_icons
from custom_components.favicon.routes import APPLE_TOUCH_ICON_PATHS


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


if __name__ == "__main__":
    unittest.main()
