"""Builds the single HTML page shown in the pywebview window.

The UI source lives in ``web/`` as ordinary files (``index.html``,
``styles.css``, ``js/*.js``) so it can be edited with normal tooling and even
opened directly in a browser. At runtime, local stylesheet/script references
in ``index.html`` are inlined so pywebview can load the page from a string,
with no file server or path handling needed.
"""

import os
import re

WEB_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "web")
INDEX_FILE = "index.html"

_STYLESHEET_RE = re.compile(r'<link\s+rel="stylesheet"\s+href="([^"]+)"\s*/?>')
_SCRIPT_RE = re.compile(r'<script\s+src="([^"]+)"\s*></script>')


def _is_remote(ref: str) -> bool:
    return "://" in ref or ref.startswith("//")


def _read_asset(web_dir: str, ref: str) -> str:
    base = os.path.abspath(web_dir)
    path = os.path.abspath(os.path.join(base, ref))
    if os.path.commonpath([base, path]) != base:
        raise ValueError(f"Asset path escapes the web directory: {ref}")
    with open(path, "r", encoding="utf-8") as f:
        return f.read()


def build_html(web_dir: str = WEB_DIR) -> str:
    """Return ``index.html`` with local CSS and JS files inlined.

    Remote references (``https://...``) are left untouched.
    Raises ``FileNotFoundError`` if a referenced local file is missing.
    """
    html = _read_asset(web_dir, INDEX_FILE)

    def inline_css(match: "re.Match[str]") -> str:
        ref = match.group(1)
        if _is_remote(ref):
            return match.group(0)
        return f"<style>\n{_read_asset(web_dir, ref)}</style>"

    def inline_js(match: "re.Match[str]") -> str:
        ref = match.group(1)
        if _is_remote(ref):
            return match.group(0)
        return f"<script>\n{_read_asset(web_dir, ref)}</script>"

    html = _STYLESHEET_RE.sub(inline_css, html)
    html = _SCRIPT_RE.sub(inline_js, html)
    return html
