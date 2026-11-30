# hotdocs-criterion: sha256:cbe8c4ef528348316001ef0ff8349bc7e82785e9362d75a857484cd41afe3fe5
"""AC-VREN-006: asset_text() returns viewer.js unchanged; stylesheet() defines every listed class."""

import re
from pathlib import Path

import erd_viewer_render


SELECTORS = [
    "dmt-viewer",
    "dmt-node",
    "dmt-edge",
    "dmt-marker",
    "dmt-title",
    "dmt-col",
    "dmt-minimap",
    "dmt-minimap-view",
    "chg-added",
    "chg-changed",
    "chg-dropped",
    "dmt-dim",
    "dmt-highlight",
    "dmt-viewer-host",
    "dmt-scene",
    "dmt-minimap-host",
]


def _asset_path():
    module_file = Path(erd_viewer_render.__file__).resolve()
    gen = next(p for p in module_file.parents if p.name == "gen")
    return gen / "erd-viewer-render" / "static" / "viewer.js"


def _strip_comments(css):
    return re.sub(r"/\*.*?\*/", "", css, flags=re.DOTALL)


def test_asset_text_equals_viewer_js_file_text():
    path = _asset_path()
    assert path.is_file(), "asset missing: " + str(path)
    expected = path.read_text(encoding="utf-8")
    text = erd_viewer_render.asset_text()
    assert isinstance(text, str)
    assert text == expected


def test_asset_text_is_stable_across_calls():
    assert erd_viewer_render.asset_text() == erd_viewer_render.asset_text()


def test_stylesheet_contains_every_listed_selector():
    css = erd_viewer_render.stylesheet()
    assert isinstance(css, str)
    body = _strip_comments(css)
    missing = []
    for name in SELECTORS:
        # The class selector must appear as a whole token, so ".dmt-viewer"
        # is not satisfied merely by ".dmt-viewer-host".
        pattern = r"\." + re.escape(name) + r"(?![\w-])"
        if not re.search(pattern, body):
            missing.append("." + name)
    assert missing == [], "stylesheet lacks selectors: " + repr(missing)