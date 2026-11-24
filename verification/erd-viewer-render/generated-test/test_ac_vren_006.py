# hotdocs-criterion: sha256:ff11504eae50ff44b230fa869e73ece567ba27b3b00e21a4d6e4bf02cf352856
import re
from pathlib import Path

import erd_viewer_render


def _asset_path():
    module_file = Path(erd_viewer_render.__file__).resolve()
    gen = next(p for p in module_file.parents if p.name == "gen")
    return gen / "erd-viewer-render" / "static" / "viewer.js"


def test_asset_text_equals_viewer_js_file_text():
    path = _asset_path()
    assert path.is_file(), "asset file missing: " + str(path)
    raw = path.read_bytes().decode("utf-8")
    universal = path.read_text(encoding="utf-8")

    text = erd_viewer_render.asset_text()

    assert isinstance(text, str)
    assert text == raw or text == universal


def test_asset_text_is_stable_across_calls():
    assert erd_viewer_render.asset_text() == erd_viewer_render.asset_text()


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
]


def test_stylesheet_contains_every_selector():
    css = erd_viewer_render.stylesheet()
    assert isinstance(css, str)
    missing = []
    for name in SELECTORS:
        pattern = r"\." + re.escape(name) + r"(?![\w-])"
        if not re.search(pattern, css):
            missing.append(name)
    assert missing == [], "stylesheet lacks selectors: " + repr(missing)