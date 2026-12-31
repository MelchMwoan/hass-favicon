"""Direct source file patcher with backup, self-healing, fast fingerprint skip, and cache invalidation."""

from __future__ import annotations

from collections.abc import Callable, MutableMapping
import gzip
import hashlib
import json
import logging
import os
from pathlib import Path
import re
import sys
import threading
from typing import Any

from homeassistant.core import HomeAssistant

_LOGGER: logging.Logger = logging.getLogger(f"{__package__}.patcher")
_PATCH_LOCK = threading.Lock()

HASS_NAME_RE = re.compile(r"Home[\s\u00a0]+Assistant", re.IGNORECASE)
URL_SKIP_RE = re.compile(r"https?://[^\s\"'<>]*home[\s_-]*assistant", re.IGNORECASE)
SIDEBAR_EXPANDED_CSS_RE = re.compile(
    r":host\(\[expanded\]\)\s*\.title\{[^}]*\}"
)
BACKUP_DIR_PARTS = (".storage", "favicon_backups")
MANIFEST_FILENAME = "manifest.json"
META_KEY = "__meta__"


def _sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _short_hash(data: bytes) -> str:
    return _sha256(data)[:10]


def _backup_key(target: Path) -> str:
    return hashlib.sha1(str(target).encode("utf-8")).hexdigest()


def _atomic_write_bytes(path: Path, data: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = path.with_name(f".{path.name}.{os.getpid()}.{threading.get_ident()}.favicon.tmp")
    tmp_path.write_bytes(data)
    os.replace(tmp_path, path)


def _replace_brand_in_text(text: str, title: str) -> str:
    """Replace 'Home Assistant' with title while preserving URLs like home-assistant.io."""
    if not title or title == "Home Assistant":
        return text
    if not HASS_NAME_RE.search(text):
        return text

    placeholders: dict[str, str] = {}

    def _stash_url(match: re.Match[str]) -> str:
        token = f"__FAVICON_URL_{len(placeholders)}__"
        placeholders[token] = match.group(0)
        return token

    protected = URL_SKIP_RE.sub(_stash_url, text)
    replaced = HASS_NAME_RE.sub(lambda _: title, protected)
    for token, url in placeholders.items():
        replaced = replaced.replace(token, url)
    return replaced


def _replace_brand_in_json_node(node: Any, title: str) -> tuple[Any, bool]:
    """Recursively replace 'Home Assistant' in JSON string values (never keys)."""
    if isinstance(node, str):
        updated = _replace_brand_in_text(node, title)
        return updated, updated != node
    if isinstance(node, list):
        changed = False
        out = []
        for item in node:
            new_item, item_changed = _replace_brand_in_json_node(item, title)
            out.append(new_item)
            changed = changed or item_changed
        return out, changed
    if isinstance(node, dict):
        changed = False
        out_dict = {}
        for k, v in node.items():
            new_v, v_changed = _replace_brand_in_json_node(v, title)
            out_dict[k] = new_v
            changed = changed or v_changed
        return out_dict, changed
    return node, False


def get_hass_frontend_dir() -> Path | None:
    """Locate the installed hass_frontend package directory."""
    try:
        import hass_frontend  # type: ignore[import-not-found]

        frontend_dir = Path(hass_frontend.where())
        if frontend_dir.is_dir():
            return frontend_dir
    except Exception as err:  # noqa: BLE001
        _LOGGER.debug("Could not locate hass_frontend directory: %s", err)
    return None


def get_hass_frontend_version() -> str:
    """Return installed hass_frontend version string if available."""
    try:
        import hass_frontend  # type: ignore[import-not-found]

        return str(getattr(hass_frontend, "__version__", ""))
    except Exception:  # noqa: BLE001
        return ""


def get_auth_oidc_dir(hass: HomeAssistant) -> Path | None:
    """Locate custom_components/auth_oidc if installed."""
    oidc_dir = Path(hass.config.path("custom_components", "auth_oidc"))
    return oidc_dir if oidc_dir.is_dir() else None


class SourcePatcher:
    """Manages backed-up direct source file patches with fast .gz/.br synchronization."""

    def __init__(self, backup_dir: Path) -> None:
        self.backup_dir = backup_dir
        self.manifest_path = backup_dir / MANIFEST_FILENAME
        self.manifest: dict[str, Any] = self._load_manifest()

    def _load_manifest(self) -> dict[str, Any]:
        if not self.manifest_path.is_file():
            return {}
        try:
            data = json.loads(self.manifest_path.read_text(encoding="utf-8"))
            return data if isinstance(data, dict) else {}
        except Exception as err:  # noqa: BLE001
            _LOGGER.warning("Could not read favicon backup manifest: %s", err)
            return {}

    def save_manifest(self) -> None:
        self.backup_dir.mkdir(parents=True, exist_ok=True)
        _atomic_write_bytes(
            self.manifest_path,
            json.dumps(self.manifest, indent=2, sort_keys=True).encode("utf-8"),
        )

    def _ensure_backup(self, target: Path) -> bytes | None:
        """Return pristine original bytes, refreshing backup if upstream updated the file."""
        if not target.is_file():
            return None

        key = str(target)
        current_bytes = target.read_bytes()
        current_hash = _sha256(current_bytes)
        entry = self.manifest.get(key)

        if isinstance(entry, dict) and entry.get("patched_sha256") == current_hash:
            bak_path = self.backup_dir / entry["backup_file"]
            if bak_path.is_file():
                return bak_path.read_bytes()

        # First-time patch or upstream updated the file: store fresh pristine backup.
        self.backup_dir.mkdir(parents=True, exist_ok=True)
        base_id = _backup_key(target)
        bak_name = f"{base_id}.bak"
        _atomic_write_bytes(self.backup_dir / bak_name, current_bytes)

        gz_path = Path(f"{target}.gz")
        br_path = Path(f"{target}.br")
        gz_bak: str | None = None
        br_bak: str | None = None

        if gz_path.is_file():
            gz_bak = f"{base_id}.gz.bak"
            _atomic_write_bytes(self.backup_dir / gz_bak, gz_path.read_bytes())
        if br_path.is_file():
            br_bak = f"{base_id}.br.bak"
            _atomic_write_bytes(self.backup_dir / br_bak, br_path.read_bytes())

        self.manifest[key] = {
            "backup_file": bak_name,
            "original_sha256": current_hash,
            "patched_sha256": current_hash,
            "gz_backup": gz_bak,
            "br_backup": br_bak,
        }
        # Persist immediately BEFORE target is modified so an interrupted run can never lose the backup.
        self.save_manifest()
        return current_bytes

    def _sync_compressed_companions(self, target: Path, new_bytes: bytes, entry: dict[str, Any]) -> None:
        """Keep .gz in sync (fast level 1) and remove stale .br (safely backed up) so aiohttp serves fresh bytes."""
        gz_path = Path(f"{target}.gz")
        br_path = Path(f"{target}.br")

        if entry.get("gz_backup") or gz_path.is_file():
            _atomic_write_bytes(gz_path, gzip.compress(new_bytes, compresslevel=1))

        if br_path.is_file():
            # Always remove stale .br (original is preserved in br_backup) instead of running slow Brotli compression.
            br_path.unlink(missing_ok=True)

    def patch_file(self, target: Path, transform: Callable[[bytes], bytes]) -> bool:
        """Patch target using transform(original_bytes) -> new_bytes. Returns True if modified."""
        original_bytes = self._ensure_backup(target)
        if original_bytes is None:
            return False

        new_bytes = transform(original_bytes)
        entry = self.manifest[str(target)]

        if new_bytes == original_bytes:
            if target.read_bytes() != original_bytes:
                self.restore_file(target)
                return True
            return False

        new_hash = _sha256(new_bytes)
        current_bytes = target.read_bytes()
        if _sha256(current_bytes) != new_hash:
            _atomic_write_bytes(target, new_bytes)
            self._sync_compressed_companions(target, new_bytes, entry)
            entry["patched_sha256"] = new_hash
            self.save_manifest()
            return True

        entry["patched_sha256"] = new_hash
        return False

    def restore_file(self, target: Path) -> bool:
        """Restore a single backed-up file if it has not been overwritten upstream."""
        key = str(target)
        entry = self.manifest.pop(key, None)
        if not isinstance(entry, dict) or "backup_file" not in entry:
            return False

        bak_path = self.backup_dir / entry["backup_file"]
        restored = False
        try:
            if bak_path.is_file():
                if not target.is_file() or _sha256(target.read_bytes()) == entry.get("patched_sha256"):
                    _atomic_write_bytes(target, bak_path.read_bytes())
                    restored = True

                    gz_bak_name = entry.get("gz_backup")
                    if gz_bak_name:
                        gz_bak_path = self.backup_dir / gz_bak_name
                        if gz_bak_path.is_file():
                            _atomic_write_bytes(Path(f"{target}.gz"), gz_bak_path.read_bytes())

                    br_bak_name = entry.get("br_backup")
                    if br_bak_name:
                        br_bak_path = self.backup_dir / br_bak_name
                        if br_bak_path.is_file():
                            _atomic_write_bytes(Path(f"{target}.br"), br_bak_path.read_bytes())
        except Exception as err:  # noqa: BLE001
            _LOGGER.warning("Failed to restore %s: %s", target, err)
        finally:
            bak_path.unlink(missing_ok=True)
            if entry.get("gz_backup"):
                (self.backup_dir / entry["gz_backup"]).unlink(missing_ok=True)
            if entry.get("br_backup"):
                (self.backup_dir / entry["br_backup"]).unlink(missing_ok=True)

        return restored

    def restore_all(self) -> int:
        """Restore all backed-up files and clean up manifest."""
        restored_count = 0
        self.manifest.pop(META_KEY, None)
        for key in list(self.manifest.keys()):
            if self.restore_file(Path(key)):
                restored_count += 1
        self.save_manifest()
        return restored_count


def _resolve_local_file(hass: HomeAssistant, url: str | None) -> Path | None:
    if not url or not str(url).startswith("/local/"):
        return None
    rel = "www" + str(url)[len("/local") :]
    path = Path(hass.config.path(rel))
    return path if path.is_file() else None


def _versioned_url(hass: HomeAssistant, url: str | None) -> str | None:
    if not url:
        return None
    clean = str(url).replace("\\", "/")
    local_file = _resolve_local_file(hass, clean)
    if local_file and local_file.is_file():
        return f"{clean}?v={_short_hash(local_file.read_bytes())}"
    return clean


def _patch_index_html(
    original_html: str,
    title: str | None,
    favicon_url: str | None,
    apple_url: str | None,
    splash_url: str | None,
    hide_ohf_logo: bool,
    bundle_version: str | None = None,
) -> str:
    html = original_html

    if favicon_url:
        html = html.replace("/static/icons/favicon.ico", favicon_url)
    if apple_url:
        html = html.replace("/static/icons/favicon-apple-180x180.png", apple_url)
    if bundle_version:
        html = html.replace('href="/manifest.json"', f'href="/manifest.json?v={bundle_version}"')

    if splash_url:
        splash_css = (
            "<style id=\"favicon-splash-style\">"
            "#ha-launch-screen .ha-logo,#ha-launch-screen img,.ha-logo{"
            "width:auto!important;height:auto!important;max-width:50vw!important;"
            "max-height:15vh!important;object-fit:contain!important;aspect-ratio:auto!important;}"
            "</style>"
        )
        html = html.replace("</head>", f"{splash_css}</head>", 1)
        html = html.replace("/static/images/home-assistant-logo-loading.svg", splash_url)
        html = html.replace("/static/icons/favicon-192x192.png", splash_url)
        html = re.sub(
            r'(<div class="ha-launch-screen-spacer-top"></div>\s*)'
            r'(<svg[^>]*viewBox="0 0 240 240"[^>]*>.*?</svg>)',
            lambda m: f'{m.group(1)}<img class="ha-logo" src="{splash_url}" alt="{title or "Home Assistant"}">',
            html,
            flags=re.DOTALL,
        )

    if title:
        html = re.sub(r"<title>[^<]*</title>", f"<title>{title}</title>", html, count=1)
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
        html = html.replace("Could not load Home Assistant.", f"Could not load {title}.")
        html = html.replace("Some parts of Home Assistant", f"Some parts of {title}")
        html = html.replace('alt="Home Assistant"', f'alt="{title}"')

    if bundle_version:
        # Cache-bust patched app.*.js imports in index.html so browser fetches updated title immediately
        html = re.sub(
            r'(/frontend_(?:latest|es5)/app\.[0-9a-f]+\.js)(?=["\'])',
            rf'\1?fv={bundle_version}',
            html,
        )

    if hide_ohf_logo:
        html = re.sub(r'<div class="ohf-logo">.*?</div>', "", html, flags=re.DOTALL)

    return html


def _patch_authorize_html(
    original_html: str,
    title: str | None,
    favicon_url: str | None,
    apple_url: str | None,
    splash_url: str | None,
    hide_help_link: bool,
    bundle_version: str | None = None,
) -> str:
    html = original_html

    if favicon_url:
        html = html.replace("/static/icons/favicon.ico", favicon_url)
    if apple_url:
        html = html.replace("/static/icons/favicon-apple-180x180.png", apple_url)
    if bundle_version:
        html = html.replace('href="/manifest.json"', f'href="/manifest.json?v={bundle_version}"')

    extra_css_parts: list[str] = []
    if splash_url:
        extra_css_parts.append(
            ".header img{height:auto!important;max-height:8vh!important;"
            "width:auto!important;max-width:50%!important;object-fit:contain!important}"
        )
        html = html.replace("/static/icons/favicon-192x192.png", splash_url)
        html = html.replace("/static/images/home-assistant-logo-loading.svg", splash_url)
    if hide_help_link:
        extra_css_parts.append(
            'ha-button[href*="home-assistant.io/docs/authentication"]{display:none!important}'
        )
    if extra_css_parts:
        html = html.replace("</head>", f"<style>{''.join(extra_css_parts)}</style></head>", 1)

    if title:
        html = re.sub(r"<title>[^<]*</title>", f"<title>{title}</title>", html, count=1)
        html = html.replace('alt="Home Assistant"', f'alt="{title}"')

    return html


def _patch_oidc_base_html(
    original_html: str,
    title: str | None,
    favicon_url: str | None,
    hide_help_link: bool,
) -> str:
    html = original_html

    if favicon_url:
        html = re.sub(
            r'<link\s+rel="icon"\s+href="[^"]*"',
            f'<link rel="icon" href="{favicon_url}"',
            html,
            count=1,
        )

    html = html.replace(
        'alt="" class="h-14 w-14"',
        f'alt="{title or ""}" class="h-14 w-auto max-w-[240px] object-contain"',
    )
    html = html.replace('class="h-14 w-14"', 'class="h-14 w-auto max-w-[240px] object-contain"')

    if hide_help_link:
        html = re.sub(
            r'<a\s+href="\{\{\s*help_url\s*\}\}".*?</a>',
            "",
            html,
            flags=re.DOTALL,
        )

    return html


def _patch_app_bundle_title(
    original_js: str,
    title: str | None,
    bundle_version: str | None = None,
) -> str:
    """Patch HA's native SPA document.title, offline fallback strings, and immutable cache URLs."""
    js = original_js

    if title and title != "Home Assistant":
        escaped_js_str = json.dumps(title)  # includes surrounding quotes
        inner = escaped_js_str[1:-1]
        js = js.replace(' – Home Assistant`:"Home Assistant"', f' – {inner}`:{escaped_js_str}')
        js = js.replace(' - Home Assistant`:"Home Assistant"', f' - {inner}`:{escaped_js_str}')
        js = js.replace(' – Home Assistant":"Home Assistant"', f' – {inner}":{escaped_js_str}')

        # Hardcoded offline / startup / safe-mode fallback strings in app.*.js (used before translations load)
        js = js.replace("Unable to connect to Home Assistant.", f"Unable to connect to {inner}.")
        js = js.replace("your Home Assistant is not currently connected.", f"your {inner} is not currently connected.")
        js = js.replace("Home Assistant will not start until", f"{inner} will not start until")
        js = js.replace("Restart Home Assistant to exit safe mode.", f"Restart {inner} to exit safe mode.")

    if bundle_version:
        # Bust Chrome's 1-year `immutable` HTTP disk cache for patched translation JSONs and webpack chunks (e.g. ha-sidebar).
        # Keep the original `.u=e=>(...+".js")` expression verbatim so tools like ha_mcp_tools can still parse it,
        # and wrap `.u` immediately afterwards instead.
        js = re.sub(
            r"(`/static/translations/\$\{[^}]+\})(`)",
            rf"\1?fv={bundle_version}\2",
            js,
        )
        js = re.sub(
            r'(\b([\w$]+)\.u=([\w$]+)=>\(\(\{[^}]*\}\[\3\]\|\|\3\)\+"\."\+\{[^}]*\}\[\3\]\+"\.js"\))',
            rf'\1,((o)=>{{ \2.u=(e)=>o(e)+"?fv={bundle_version}" }}) (\2.u)',
            js,
            count=1,
        )

    return js


def _patch_sidebar_bundle(original_js: str, title: str | None, splash_url: str | None) -> str:
    """Patch ha-sidebar's default title and top-left logo CSS directly inside the HA JS chunk."""
    js = original_js
    if title and title != "Home Assistant":
        escaped = json.dumps(title)
        js = js.replace('this.sidebarTitle="Home Assistant"', f"this.sidebarTitle={escaped}")

    if splash_url:
        safe_url = splash_url.replace('"', "%22").replace("\\", "/")
        logo_css = (
            ":host([expanded]) .title{"
            "opacity:1;max-width:100%;transition-delay:0s,80ms;"
            "position:relative;color:transparent!important;min-height:40px;line-height:40px}"
            ':host([expanded]) .title::after{'
            'content:"";visibility:visible;position:absolute;left:35%;transform:translateX(-50%);'
            f'width:100%;height:100%;pointer-events:none;background-image:url("{safe_url}");'
            "background-repeat:no-repeat;background-size:contain;background-position:center}"
        )
        js = SIDEBAR_EXPANDED_CSS_RE.sub(lambda _: logo_css, js, count=1)

    return js


def invalidate_auth_oidc_caches() -> None:
    """Clear auth_oidc in-memory template, static hash, and translation caches."""
    loader_mod = sys.modules.get("custom_components.auth_oidc.views.loader")
    if loader_mod is not None:
        if hasattr(loader_mod, "templates") and isinstance(loader_mod.templates, dict):
            loader_mod.templates.clear()
        if hasattr(loader_mod, "computed_hashes") and isinstance(loader_mod.computed_hashes, dict):
            loader_mod.computed_hashes.clear()

    i18n_mod = sys.modules.get("custom_components.auth_oidc.views.i18n")
    if i18n_mod is not None:
        if hasattr(i18n_mod, "catalogs") and isinstance(i18n_mod.catalogs, dict):
            i18n_mod.catalogs.clear()


def _patch_json_file_brand(patcher: SourcePatcher, json_path: Path, title: str) -> bool:
    """Patch 'Home Assistant' inside a JSON translation file if present."""
    if not json_path.is_file():
        return False

    key = str(json_path)
    if key not in patcher.manifest:
        try:
            raw_bytes = json_path.read_bytes()
        except OSError:
            return False
        if b"Home Assistant" not in raw_bytes and b"home assistant" not in raw_bytes.lower():
            return False

    def _transform(orig_bytes: bytes) -> bytes:
        try:
            parsed = json.loads(orig_bytes.decode("utf-8"))
        except (UnicodeDecodeError, ValueError):
            return orig_bytes
        updated, changed = _replace_brand_in_json_node(parsed, title)
        if not changed:
            return orig_bytes
        return json.dumps(updated, ensure_ascii=False, separators=(",", ":")).encode("utf-8")

    return patcher.patch_file(json_path, _transform)


def _build_versioned_manifest(
    hass: HomeAssistant, icons: MutableMapping[str, Any]
) -> list[dict[str, Any]] | None:
    manifest_icons = icons.get("manifest")
    if not manifest_icons:
        return None
    return [
        {**item, "src": _versioned_url(hass, item.get("src")) or item.get("src")}
        for item in manifest_icons
    ]


def apply_source_patches(
    hass: HomeAssistant,
    icons: MutableMapping[str, Any],
    title: str | None,
    hide_ohf_logo: bool,
    hide_help_link: bool,
    frontend_dir: Path | None = None,
    oidc_dir: Path | None = None,
) -> dict[str, Any]:
    """Patch HA frontend and auth_oidc source files directly on disk with backups."""
    with _PATCH_LOCK:
        return _apply_source_patches_locked(
            hass, icons, title, hide_ohf_logo, hide_help_link, frontend_dir, oidc_dir
        )


def _apply_source_patches_locked(
    hass: HomeAssistant,
    icons: MutableMapping[str, Any],
    title: str | None,
    hide_ohf_logo: bool,
    hide_help_link: bool,
    frontend_dir: Path | None = None,
    oidc_dir: Path | None = None,
) -> dict[str, Any]:
    backup_dir = Path(hass.config.path(*BACKUP_DIR_PARTS))
    patcher = SourcePatcher(backup_dir)

    resolved_frontend = frontend_dir or get_hass_frontend_dir()
    resolved_oidc = oidc_dir or get_auth_oidc_dir(hass)

    favicon_url = _versioned_url(hass, icons.get("favicon"))
    apple_url = _versioned_url(hass, icons.get("apple"))
    splash_url = _versioned_url(hass, icons.get("splash"))
    versioned_manifest = _build_versioned_manifest(hass, icons)

    # Fast fingerprint check: skip full disk scan if config, icons, and HA/OIDC files haven't changed
    fingerprint = _sha256(
        json.dumps(
            {
                "patcher_version": 3,
                "title": title,
                "hide_ohf_logo": hide_ohf_logo,
                "hide_help_link": hide_help_link,
                "favicon_url": favicon_url,
                "apple_url": apple_url,
                "splash_url": splash_url,
                "manifest": versioned_manifest,
                "frontend_dir": str(resolved_frontend or ""),
                "frontend_version": get_hass_frontend_version(),
                "oidc_dir": str(resolved_oidc or ""),
            },
            sort_keys=True,
        ).encode("utf-8")
    )

    meta = patcher.manifest.get(META_KEY)
    if isinstance(meta, dict) and meta.get("fingerprint") == fingerprint:
        # Verify sentinel files still match our patched hashes (detects HA/OIDC updates immediately)
        sentinels_ok = True
        for sentinel in (
            resolved_frontend / "index.html" if resolved_frontend else None,
            resolved_frontend / "authorize.html" if resolved_frontend else None,
            resolved_oidc / "views" / "templates" / "base.html" if resolved_oidc else None,
        ):
            if sentinel and sentinel.is_file():
                entry = patcher.manifest.get(str(sentinel))
                if not isinstance(entry, dict) or _sha256(sentinel.read_bytes()) != entry.get("patched_sha256"):
                    sentinels_ok = False
                    break
        if sentinels_ok:
            invalidate_auth_oidc_caches()
            _LOGGER.debug("[apply_source_patches] Fingerprint unchanged, skipping disk re-patch")
            return {
                "frontend_files": 0,
                "bundles": 0,
                "translations": 0,
                "oidc_files": 0,
                "skipped": True,
                "versioned_manifest": versioned_manifest,
            }

    stats: dict[str, Any] = {
        "frontend_files": 0,
        "bundles": 0,
        "translations": 0,
        "oidc_files": 0,
        "skipped": False,
        "versioned_manifest": versioned_manifest,
    }

    favicon_file = _resolve_local_file(hass, icons.get("favicon"))
    apple_file = _resolve_local_file(hass, icons.get("apple"))
    splash_file = _resolve_local_file(hass, icons.get("splash"))

    # 1. Patch hass_frontend static icons, HTML, JS bundles, and translations
    if resolved_frontend and resolved_frontend.is_dir():
        icons_dir = resolved_frontend / "static" / "icons"
        if icons_dir.is_dir():
            if favicon_file:
                fav_bytes = favicon_file.read_bytes()
                if patcher.patch_file(icons_dir / "favicon.ico", lambda _, b=fav_bytes: b):
                    stats["frontend_files"] += 1

            if apple_file:
                apple_bytes = apple_file.read_bytes()
                if patcher.patch_file(icons_dir / "favicon-apple-180x180.png", lambda _, b=apple_bytes: b):
                    stats["frontend_files"] += 1

            manifest_icons = icons.get("manifest") or []
            size_to_bytes: dict[str, bytes] = {}
            for item in manifest_icons:
                size = item.get("sizes")
                src_file = _resolve_local_file(hass, item.get("src"))
                if size and src_file:
                    size_to_bytes[size] = src_file.read_bytes()

            fallback_png = (
                size_to_bytes.get("512x512")
                or size_to_bytes.get("192x192")
                or (apple_file.read_bytes() if apple_file and apple_file.suffix.lower() == ".png" else None)
            )

            for size_name in ("16x16", "32x32", "192x192", "384x384", "512x512", "1024x1024"):
                target_icon = icons_dir / f"favicon-{size_name}.png"
                replacement = size_to_bytes.get(size_name) or fallback_png
                if replacement and target_icon.is_file():
                    if patcher.patch_file(target_icon, lambda _, b=replacement: b):
                        stats["frontend_files"] += 1

            if fallback_png:
                for mask_file in icons_dir.glob("maskable_icon-*.png"):
                    if patcher.patch_file(mask_file, lambda _, b=fallback_png: b):
                        stats["frontend_files"] += 1

        loading_svg = resolved_frontend / "static" / "images" / "home-assistant-logo-loading.svg"
        if splash_file and splash_file.suffix.lower() == ".svg" and loading_svg.is_file():
            svg_bytes = splash_file.read_bytes()
            if patcher.patch_file(loading_svg, lambda _, b=svg_bytes: b):
                stats["frontend_files"] += 1

        bundle_version = fingerprint[:10] if ((title and title != "Home Assistant") or splash_url) else None

        index_html = resolved_frontend / "index.html"
        if index_html.is_file():
            if patcher.patch_file(
                index_html,
                lambda orig: _patch_index_html(
                    orig.decode("utf-8"),
                    title,
                    favicon_url,
                    apple_url,
                    splash_url,
                    hide_ohf_logo,
                    bundle_version=bundle_version,
                ).encode("utf-8"),
            ):
                stats["frontend_files"] += 1

        authorize_html = resolved_frontend / "authorize.html"
        if authorize_html.is_file():
            if patcher.patch_file(
                authorize_html,
                lambda orig: _patch_authorize_html(
                    orig.decode("utf-8"),
                    title,
                    favicon_url,
                    apple_url,
                    splash_url,
                    hide_help_link,
                    bundle_version=bundle_version,
                ).encode("utf-8"),
            ):
                stats["frontend_files"] += 1

        # Native JS bundle patching: SPA document.title & ha-sidebar logo/title (ZERO frontend JS injection!)
        for bundle_dir_name in ("frontend_latest", "frontend_es5"):
            bundle_dir = resolved_frontend / bundle_dir_name
            if not bundle_dir.is_dir():
                continue

            # 1a. Patch app.*.js & onboarding.*.js for native document.title + cache-busting
            if bundle_version:
                for pattern in ("app.*.js", "onboarding.*.js"):
                    for js_file in bundle_dir.glob(pattern):
                        if patcher.patch_file(
                            js_file,
                            lambda orig: _patch_app_bundle_title(
                                orig.decode("utf-8"), title, bundle_version=bundle_version
                            ).encode("utf-8"),
                        ):
                            stats["bundles"] += 1

            # 1b. Patch the ha-sidebar chunk for native sidebarTitle + top-left logo CSS
            if (title and title != "Home Assistant") or splash_url:
                for js_file in bundle_dir.glob("*.js"):
                    if js_file.name.startswith(("app.", "onboarding.")):
                        continue
                    try:
                        raw = js_file.read_bytes()
                    except OSError:
                        continue
                    if b"sidebarTitle" not in raw:
                        continue
                    if patcher.patch_file(
                        js_file,
                        lambda orig: _patch_sidebar_bundle(orig.decode("utf-8"), title, splash_url).encode("utf-8"),
                    ):
                        stats["bundles"] += 1

        # Patch HA frontend translation JSONs (fast pre-filter + gzip level 1)
        if title and title != "Home Assistant":
            translations_dir = resolved_frontend / "static" / "translations"
            if translations_dir.is_dir():
                for json_file in translations_dir.rglob("*.json"):
                    if _patch_json_file_brand(patcher, json_file, title):
                        stats["translations"] += 1

        # Bump Service Worker files with the current fingerprint so browsers automatically
        # invalidate Workbox / CacheStorage entries when branding changes.
        sw_stamp = (
            f"\n/* favicon-v:{fingerprint[:12]} */\n"
            'self.addEventListener("activate",e=>{e.waitUntil(caches.keys().then(k=>Promise.all(k.map(n=>caches.delete(n)))))});\n'
        ).encode("utf-8")
        for sw_name in ("service_worker.js", "sw-modern.js", "sw-legacy.js"):
            sw_file = resolved_frontend / sw_name
            if sw_file.is_file():
                if patcher.patch_file(sw_file, lambda orig, s=sw_stamp: orig + s):
                    stats["frontend_files"] += 1

    # 2. Patch auth_oidc templates, brand icons, and translations
    if resolved_oidc and resolved_oidc.is_dir():
        oidc_logo_source = splash_file or apple_file or favicon_file
        if oidc_logo_source:
            logo_bytes = oidc_logo_source.read_bytes()
            for brand_name in ("icon.png", "icon@2x.png"):
                brand_file = resolved_oidc / "brand" / brand_name
                if brand_file.is_file():
                    if patcher.patch_file(brand_file, lambda _, b=logo_bytes: b):
                        stats["oidc_files"] += 1

        base_html = resolved_oidc / "views" / "templates" / "base.html"
        if base_html.is_file():
            if patcher.patch_file(
                base_html,
                lambda orig: _patch_oidc_base_html(
                    orig.decode("utf-8"),
                    title,
                    favicon_url,
                    hide_help_link,
                ).encode("utf-8"),
            ):
                stats["oidc_files"] += 1

        if title and title != "Home Assistant":
            oidc_tr_dir = resolved_oidc / "views" / "translations"
            if oidc_tr_dir.is_dir():
                for json_file in oidc_tr_dir.glob("*.json"):
                    if _patch_json_file_brand(patcher, json_file, title):
                        stats["oidc_files"] += 1

        invalidate_auth_oidc_caches()

    patcher.manifest[META_KEY] = {"fingerprint": fingerprint}
    patcher.save_manifest()
    _LOGGER.info(
        "[apply_source_patches] Patched frontend=%d, bundles=%d, translations=%d, oidc=%d",
        stats["frontend_files"],
        stats["bundles"],
        stats["translations"],
        stats["oidc_files"],
    )
    return stats


def restore_source_patches(hass: HomeAssistant) -> int:
    """Restore all source files patched by hass-favicon and invalidate OIDC caches."""
    with _PATCH_LOCK:
        backup_dir = Path(hass.config.path(*BACKUP_DIR_PARTS))
        patcher = SourcePatcher(backup_dir)
        count = patcher.restore_all()
        invalidate_auth_oidc_caches()
        _LOGGER.info("[restore_source_patches] Restored %d file(s)", count)
        return count
