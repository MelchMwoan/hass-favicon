"""Icon discovery helpers for hass-favicon."""

from collections.abc import MutableMapping
import logging
from pathlib import Path
import re

from homeassistant.core import HomeAssistant

_LOGGER: logging.Logger = logging.getLogger(f"{__package__}.__init__")

APPLE_ICON_PREFIX = "favicon-apple-"
SPLASH_ICON_PREFIX = "favicon-splash-"
ICON_SIZE_PATTERN = re.compile(r"^favicon-(\d+x\d+)\..+")


def find_icons(hass: HomeAssistant, path_str: str) -> MutableMapping:
    """Find icons in folder."""
    icons: MutableMapping = {}
    manifest: list = []
    if not path_str or not path_str.startswith("/local/"):
        _LOGGER.error("Invalid Path: %s", path_str)
        return icons

    path: Path = Path(path_str)
    localpath_str: str = "www" + path_str[len("/local") :]
    localpath: Path = Path(hass.config.path(localpath_str))
    _LOGGER.info("Looking for icons in: %s", localpath)

    for fn in localpath.iterdir():
        fn_name = fn.name

        if fn_name == "favicon.ico":
            icons["favicon"] = path / fn_name
            _LOGGER.info("Found favicon: %s", icons["favicon"])

        if fn_name.startswith(APPLE_ICON_PREFIX):
            icons["apple"] = path / fn_name
            _LOGGER.info("Found apple icon: %s", icons["apple"])

        icon = ICON_SIZE_PATTERN.search(fn_name)
        if icon:
            manifest.append(
                {
                    "src": path / fn_name,
                    "sizes": icon.group(1),
                    "type": "image/png",
                }
            )
            _LOGGER.info("Found icon: %s", path / fn_name)

        if fn_name.startswith(SPLASH_ICON_PREFIX):
            icons["splash"] = path / fn_name
            _LOGGER.info("Found splash replacer icon: %s", icons["splash"])

    if manifest:
        icons["manifest"] = manifest
    _LOGGER.debug("[find_icons] icons: %s", icons)
    return icons
