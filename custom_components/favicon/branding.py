"""HTML/JS patch builders for hass-favicon."""

from collections.abc import MutableMapping
import json


def build_branding_head_patch(title: str | None, icons: MutableMapping) -> str:
    """Build a head patch that applies title/favicon branding before first paint."""
    if not title and "favicon" not in icons and "apple" not in icons and "splash" not in icons:
        return ""

    desired = title or "Home Assistant"
    favicon = str(icons.get("favicon", "/static/icons/favicon.ico")).replace("\\", "/")
    apple = str(icons.get("apple", "/static/icons/favicon-apple-180x180.png")).replace("\\", "/")
    splash = str(icons.get("splash", "")).replace("\\", "/")

    splash_style = ""
    if "splash" in icons:
        splash_style = """
    <style id="favicon-splash-style">
        #ha-launch-screen .ha-logo,
        #ha-launch-screen img,
        #ha-launch-screen svg,
        .ha-launch-screen-logo,
        .ha-logo {
            width: auto !important;
            height: auto !important;
            max-width: 50vw !important;
            max-height: 15vh !important;
            object-fit: contain !important;
            aspect-ratio: auto !important;
        }
    </style>
        """

    return f"""{splash_style}
    <script>
        (() => {{
            const desiredTitle = {json.dumps(desired)};
            const faviconHref = {json.dumps(favicon)};
            const appleHref = {json.dumps(apple)};
            const splashHref = {json.dumps(splash)};
            const faviconVersionedHref = `${{faviconHref}}?favicon_v=1`;
            const appleVersionedHref = `${{appleHref}}?favicon_v=1`;
            const splashVersionedHref = splashHref ? `${{splashHref}}?favicon_v=1` : '';
            let applyingIcons = false;
            let applyScheduled = false;
            const hassNamePattern = /home[\\s\\u00a0]+assistant/gi;
            const hassNamePatternSingle = /home[\\s\\u00a0]+assistant/i;
            const replaceHassName = (value) => String(value || '').replace(hassNamePattern, desiredTitle);

            const setMeta = (name, content) => {{
                if (!content) return;
                let metaEl = document.head.querySelector(`meta[name="${{name}}"]`);
                if (!metaEl) {{
                    metaEl = document.createElement('meta');
                    metaEl.setAttribute('name', name);
                    document.head.appendChild(metaEl);
                }}
                if (metaEl.getAttribute('content') !== content) {{
                    metaEl.setAttribute('content', content);
                }}
            }};

            const applyTitle = () => {{
                const currentTitle = document.title || '';
                let nextTitle = currentTitle;

                if (hassNamePatternSingle.test(currentTitle)) {{
                    nextTitle = replaceHassName(currentTitle);
                }} else if (!currentTitle) {{
                    nextTitle = desiredTitle;
                }}

                if (nextTitle !== currentTitle) {{
                    document.title = nextTitle;
                }}

                if (desiredTitle) {{
                    setMeta('apple-mobile-web-app-title', desiredTitle);
                    setMeta('application-name', desiredTitle);
                }}
            }};

            const setIcon = (rel, href) => {{
                let iconEls = Array.from(document.head.querySelectorAll(`link[rel="${{rel}}"]`));
                if (iconEls.length === 0) {{
                    const iconEl = document.createElement('link');
                    iconEl.setAttribute('rel', rel);
                    iconEl.setAttribute('href', href);
                    document.head.appendChild(iconEl);
                }} else {{
                    iconEls.forEach((iconEl) => {{
                        if (iconEl.getAttribute('href') !== href) {{
                            iconEl.setAttribute('href', href);
                        }}
                    }});
                }}
            }};

            const enforceIcons = () => {{
                if (applyingIcons) {{
                    return;
                }}
                applyingIcons = true;

                setIcon('icon', faviconVersionedHref);
                setIcon('shortcut icon', faviconVersionedHref);
                setIcon('apple-touch-icon', appleVersionedHref);
                setIcon('apple-touch-icon-precomposed', appleVersionedHref);

                document.head.querySelectorAll('link[rel*="apple-touch-icon"]').forEach((el) => {{
                    const href = el.getAttribute('href') || '';
                    if (href.includes('/static/icons/favicon-apple-180x180.png')) {{
                        el.setAttribute('href', appleVersionedHref);
                    }}
                }});

                applyingIcons = false;
            }};

            const withAllRoots = (callback) => {{
                const queue = [document];
                const seen = new Set();
                while (queue.length > 0) {{
                    const root = queue.shift();
                    if (!root || seen.has(root)) {{
                        continue;
                    }}
                    seen.add(root);
                    callback(root);

                    const scope = root instanceof Document ? root.documentElement : root;
                    if (!scope || !scope.querySelectorAll) {{
                        continue;
                    }}
                    scope.querySelectorAll('*').forEach((el) => {{
                        if (el.shadowRoot) {{
                            queue.push(el.shadowRoot);
                        }}
                    }});
                }}
            }};

            const shouldSkipTextNode = (node) => {{
                if (!node || !node.parentElement) {{
                    return true;
                }}
                const tag = node.parentElement.tagName;
                return tag === 'SCRIPT' || tag === 'STYLE' || tag === 'NOSCRIPT';
            }};

            const applyBodyBranding = () => {{
                withAllRoots((root) => {{
                    if (desiredTitle && desiredTitle !== 'Home Assistant') {{
                        const rootNode = root instanceof Document ? root.documentElement : root;
                        if (rootNode) {{
                            const walker = document.createTreeWalker(rootNode, NodeFilter.SHOW_TEXT);
                            let textNode = walker.nextNode();
                            while (textNode) {{
                                if (!shouldSkipTextNode(textNode) && textNode.textContent && hassNamePatternSingle.test(textNode.textContent)) {{
                                    textNode.textContent = replaceHassName(textNode.textContent);
                                }}
                                textNode = walker.nextNode();
                            }}
                        }}

                        if (root.querySelectorAll) {{
                            root.querySelectorAll('[aria-label], [title], [alt]').forEach((el) => {{
                                ['aria-label', 'title', 'alt'].forEach((attr) => {{
                                    const value = el.getAttribute(attr);
                                    if (value && hassNamePatternSingle.test(value)) {{
                                        el.setAttribute(attr, replaceHassName(value));
                                    }}
                                }});
                            }});
                        }}
                    }}

                    if (!splashVersionedHref || !root.querySelectorAll) {{
                        return;
                    }}

                    root.querySelectorAll('img[src*="home-assistant-logo-loading.svg"], img[src*="/static/icons/favicon-192x192.png"]').forEach((imgEl) => {{
                        if (imgEl.getAttribute('src') !== splashVersionedHref) {{
                            imgEl.setAttribute('src', splashVersionedHref);
                        }}
                    }});

                    root.querySelectorAll('svg[viewBox="0 0 240 240"]').forEach((svgEl) => {{
                        if (svgEl.dataset.faviconPatched === 'true') {{
                            return;
                        }}
                        const replacement = document.createElement('img');
                        replacement.setAttribute('src', splashVersionedHref);
                        replacement.setAttribute('alt', desiredTitle);
                        replacement.className = svgEl.getAttribute('class') || '';
                        replacement.style.maxWidth = '50vw';
                        replacement.style.maxHeight = '15vh';
                        replacement.style.width = 'auto';
                        replacement.style.height = 'auto';
                        replacement.style.objectFit = 'contain';
                        svgEl.dataset.faviconPatched = 'true';
                        svgEl.replaceWith(replacement);
                    }});
                }});
            }};

            applyTitle();
            enforceIcons();
            applyBodyBranding();

            const scheduleApply = () => {{
                if (applyScheduled) {{
                    return;
                }}
                applyScheduled = true;
                window.requestAnimationFrame(() => {{
                    applyScheduled = false;
                    applyTitle();
                    enforceIcons();
                    applyBodyBranding();
                }});
            }};

            // Re-apply after SPA route transitions.
            const patchHistoryMethod = (methodName) => {{
                const original = history[methodName];
                if (typeof original !== 'function' || original.__faviconPatched) {{
                    return;
                }}
                const wrapped = function(...args) {{
                    const result = original.apply(this, args);
                    scheduleApply();
                    return result;
                }};
                wrapped.__faviconPatched = true;
                history[methodName] = wrapped;
            }};

            patchHistoryMethod('pushState');
            patchHistoryMethod('replaceState');
            window.addEventListener('popstate', scheduleApply);

            const titleEl = document.querySelector('title');
            if (titleEl) {{
                const observer = new MutationObserver(() => {{
                    if (!document.title || document.title.includes('Home Assistant')) {{
                        scheduleApply();
                    }}
                }});
                observer.observe(titleEl, {{ childList: true, characterData: true, subtree: true }});
            }}

            const bodyObserver = new MutationObserver(() => {{
                scheduleApply();
            }});
            if (document.documentElement) {{
                bodyObserver.observe(document.documentElement, {{ childList: true, characterData: true, subtree: true }});
            }}

            window.addEventListener('DOMContentLoaded', scheduleApply, {{ once: true }});
        }})();
    </script>
    """


def build_sidebar_title_patch(title: str, splash_url: str | None = None) -> str:
    """Patch sidebar title once custom element is defined."""
    resolved_splash = (splash_url or "").replace("\\", "/")
    has_splash = bool(resolved_splash)

    return f"""
    <script type="module">
        customElements.whenDefined('ha-sidebar').then(() => {{
            const Sidebar = customElements.get('ha-sidebar');
            const desiredTitle = {json.dumps(title)};
            const splashSidebarUrl = {json.dumps(resolved_splash)};
            if (!Sidebar || Sidebar.prototype.__faviconPatched) {{
                return;
            }}

            Sidebar.prototype.__faviconPatched = true;
            const originalUpdated = Sidebar.prototype.updated;
            Sidebar.prototype.updated = function(changedProperties) {{
                originalUpdated.bind(this)(changedProperties);
                const root = this.shadowRoot;
                if (!root) {{
                    return;
                }}

                const titleEl = root.querySelector('.title');
                if (titleEl && titleEl.textContent) {{
                    const nextTitle = titleEl.textContent.includes('Home Assistant')
                        ? titleEl.textContent.replace(/Home Assistant/g, desiredTitle)
                        : titleEl.textContent;
                    if (nextTitle !== titleEl.textContent) {{
                        titleEl.textContent = nextTitle;
                    }}
                }}

                if (!{str(has_splash).lower()} || root.querySelector('#favicon-sidebar-title-style')) {{
                    return;
                }}

                const styleEl = document.createElement('style');
                styleEl.id = 'favicon-sidebar-title-style';
                styleEl.textContent = `
                    .title {{
                      position: relative;
                      color: transparent;
                      min-height: 40px;
                      line-height: 40px;
                    }}

                    .title::after {{
                      content: "";
                      visibility: visible;
                      position: absolute;
                      left: 35%;
                      transform: translateX(-50%);
                      width: 100%;
                      height: 100%;
                      pointer-events: none;
                      background-image: url("${{splashSidebarUrl}}");
                      background-repeat: no-repeat;
                      background-size: contain;
                      background-position: center;
                    }}
                `;
                root.appendChild(styleEl);
            }};
        }});
    </script>
    """


def build_auth_provider_patch(title: str) -> str:
    """Patch auth provider labels without interval polling."""
    return f"""
    <script>
        (() => {{
            const desiredLocal = {json.dumps(f"{title} Local")};

            const patchProviderLabels = () => {{
                const providerPicker = document.querySelector('ha-pick-auth-provider');
                const root = providerPicker && providerPicker.shadowRoot;
                if (!root) {{
                    return false;
                }}

                let patched = false;
                root.querySelectorAll('ha-list-item').forEach((item) => {{
                    item.childNodes.forEach((node) => {{
                        if (node.nodeType === Node.TEXT_NODE && node.textContent.includes('Home Assistant Local')) {{
                            node.textContent = node.textContent.replace(/Home Assistant Local/g, desiredLocal);
                            patched = true;
                        }}
                    }});
                }});
                return patched;
            }};

            if (patchProviderLabels()) {{
                return;
            }}

            const observer = new MutationObserver(() => {{
                if (patchProviderLabels()) {{
                    observer.disconnect();
                }}
            }});
            observer.observe(document.documentElement, {{ childList: true, subtree: true }});
        }})();
    </script>
    """


def build_hide_ohf_logo_patch() -> str:
    """Patch to hide the Open Home Foundation logo on the loading screen."""
    return """
    <script>
        (() => {
            const hideOhfLogo = () => {
                const ohfLogo = document.querySelector('.ohf-logo');
                if (ohfLogo) {
                    ohfLogo.remove();
                    return true;
                }
                return false;
            };

            if (hideOhfLogo()) {
                return;
            }

            const observer = new MutationObserver(() => {
                if (hideOhfLogo()) {
                    observer.disconnect();
                }
            });
            observer.observe(document.documentElement, { childList: true, subtree: true });
        })();
    </script>
    """


def build_hide_help_link_patch() -> str:
    """Patch to hide the Home Assistant Help link on the login page."""
    return """
    <script>
        (() => {
            const hideHelpLink = () => {
                const helpButtons = document.querySelectorAll('ha-button[href*="home-assistant.io/docs/authentication"]');
                let hidden = false;
                helpButtons.forEach((button) => {
                    if (button.textContent.includes('Help')) {
                        button.remove();
                        hidden = true;
                    }
                });
                return hidden;
            };

            if (hideHelpLink()) {
                return;
            }

            const observer = new MutationObserver(() => {
                if (hideHelpLink()) {
                    observer.disconnect();
                }
            });
            observer.observe(document.documentElement, { childList: true, subtree: true });
        })();
    </script>
    """
