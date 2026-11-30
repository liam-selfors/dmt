# hotdocs-criterion: sha256:b648f88de5291201c996049328fde7794816f95e9237e902233949edf4db24ce
"""AC-VREN-006: asset_text() returns viewer.js unchanged; stylesheet() defines every listed class."""

import re
from pathlib import Path

import erd_viewer_render


SELECTORS = [
    ".dmt-viewer",
    ".dmt-node",
    ".dmt-edge",
    ".dmt-marker",
    ".dmt-title",
    ".dmt-col",
    ".dmt-minimap",
    ".dmt-minimap-view",
    ".chg-added",
    ".chg-changed",
    ".chg-dropped",
    ".dmt-dim",
    ".dmt-highlight",
    ".dmt-viewer-host",
    ".dmt-scene",
    ".dmt-minimap-host",
]


def _asset_path():
    return Path(erd_viewer_render.__file__).resolve().parent / "static" / "viewer.js"


def _strip_comments(css):
    return re.sub(r"/\*.*?\*/", "", css, flags=re.DOTALL)


def test_asset_text_equals_viewer_js_read_as_utf8():
    path = _asset_path()
    assert path.is_file(), "missing asset: " + str(path)
    expected = path.read_bytes().decode("utf-8")
    text = erd_viewer_render.asset_text()
    assert isinstance(text, str)
    assert text == expected


def test_asset_text_is_stable_across_calls():
    assert erd_viewer_render.asset_text() == erd_viewer_render.asset_text()


def test_stylesheet_contains_every_selector():
    css = erd_viewer_render.stylesheet()
    assert isinstance(css, str)
    body = _strip_comments(css)
    missing = []
    for selector in SELECTORS:
        # The class name must appear whole: ".dmt-minimap" must not be
        # satisfied only by ".dmt-minimap-view" or ".dmt-minimap-host".
        pattern = re.escape(selector) + r"(?![\w-])"
        if not re.search(pattern, body):
            missing.append(selector)
    assert missing == [], "stylesheet lacks selectors: " + repr(missing)