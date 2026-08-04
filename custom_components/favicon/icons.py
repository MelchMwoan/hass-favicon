"""Icon discovery helpers for hass-favicon."""

from collections.abc import MutableMapping
import logging
from pathlib import Path
import re

from homeassistant.core import HomeAssistant

_LOGGER: logging.Logger = logging.getLogger(f"{__package__}.__init__")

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

    if not localpath.exists() or not localpath.is_dir():
        _LOGGER.error("Icon directory does not exist: %s", localpath)
        return icons

    for fn in localpath.iterdir():
        if not fn.is_file():
            continue
        fn_name = fn.name
        fn_src = str(path / fn_name).replace("\\", "/")

        if fn_name == "favicon.ico":
            icons["favicon"] = fn_src
            _LOGGER.info("Found favicon: %s", fn_src)

        icon = ICON_SIZE_PATTERN.search(fn_name)
        if icon:
            manifest.append(
                {
                    "src": fn_src,
                    "sizes": icon.group(1),
                    "type": "image/png",
                }
            )
            _LOGGER.info("Found icon: %s", fn_src)

        if fn_name.startswith(SPLASH_ICON_PREFIX):
            icons["splash"] = fn_src
            _LOGGER.info("Found splash replacer icon: %s", fn_src)

    # Resolve apple icon (prefer 180x180, then 192x192, 512x512, splash, or favicon)
    for size_key in ("favicon-180x180.png", "favicon-192x192.png", "favicon-512x512.png"):
        if (localpath / size_key).is_file():
            icons["apple"] = str(path / size_key).replace("\\", "/")
            _LOGGER.info("Using %s as apple icon", icons["apple"])
            break

    if "apple" not in icons:
        if "splash" in icons:
            icons["apple"] = icons["splash"]
        elif "favicon" in icons:
            icons["apple"] = icons["favicon"]

    if "apple" in icons:
        apple_src = str(icons["apple"]).replace("\\", "/")
        if not any(item.get("src") == apple_src for item in manifest):
            manifest.append(
                {
                    "src": apple_src,
                    "sizes": "180x180",
                    "type": "image/png",
                }
            )

    if manifest:
        icons["manifest"] = manifest
    _LOGGER.debug("[find_icons] icons: %s", icons)
    return icons
