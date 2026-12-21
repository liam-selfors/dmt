# hotdocs-criterion: sha256:46f31328ce2d0b549135814459d958889beb866c402076eb9ec01b08bf3d7a3f
"""AC-VREN-006: asset_text() returns viewer.js unchanged; stylesheet() defines every listed class."""

import re
from pathlib import Path

import erd_viewer_render


REQUIRED_CLASSES = [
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


def _selector_classes(css):
    """Every class name appearing in a rule's selector prelude (text before '{')."""
    without_comments = re.sub(r"/\*.*?\*/", "", css, flags=re.S)
    preludes = re.findall(r"([^{};]+)\{", without_comments)
    classes = set()
    for prelude in preludes:
        for name in re.findall(r"\.(-?[_a-zA-Z][_a-zA-Z0-9-]*)", prelude):
            classes.add(name)
    return classes


def test_asset_text_equals_viewer_js_file_text():
    path = _asset_path()
    assert path.is_file(), "missing asset: " + str(path)
    expected = path.read_bytes().decode("utf-8")
    text = erd_viewer_render.asset_text()
    assert isinstance(text, str)
    assert text != ""
    assert text == expected


def test_asset_text_is_stable_across_calls():
    assert erd_viewer_render.asset_text() == erd_viewer_render.asset_text()


def test_stylesheet_defines_every_listed_class_as_a_selector():
    css = erd_viewer_render.stylesheet()
    assert isinstance(css, str)
    defined = _selector_classes(css)
    missing = [name for name in REQUIRED_CLASSES if name not in defined]
    assert missing == [], "stylesheet lacks selectors for: " + repr(missing)


def test_stylesheet_contains_each_selector_text():
    css = erd_viewer_render.stylesheet()
    for name in REQUIRED_CLASSES:
        pattern = r"\." + re.escape(name) + r"(?![_a-zA-Z0-9-])"
        assert re.search(pattern, css), "selector ." + name + " not found in stylesheet"