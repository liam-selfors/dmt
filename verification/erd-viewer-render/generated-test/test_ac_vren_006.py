# hotdocs-criterion: sha256:ae88fa9b71798e4423b66215c0612f711bb5267095d6fe90f2b40d4ad622c0d0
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
]


def _asset_path():
    module_file = Path(erd_viewer_render.__file__).resolve()
    gen = next((p for p in module_file.parents if p.name == "gen"), None)
    if gen is not None:
        candidate = gen / "erd-viewer-render" / "static" / "viewer.js"
        if candidate.is_file():
            return candidate
    for parent in module_file.parents:
        candidate = parent / "static" / "viewer.js"
        if candidate.is_file():
            return candidate
    raise AssertionError("gen/erd-viewer-render/static/viewer.js not found")


def _selector_text(css):
    no_comments = re.sub(r"/\*.*?\*/", "", css, flags=re.S)
    preludes = re.findall(r"([^{}]*)\{", no_comments)
    return "\n".join(preludes)


def test_asset_text_equals_viewer_js_utf8_text():
    expected = _asset_path().read_bytes().decode("utf-8")
    actual = erd_viewer_render.asset_text()
    assert isinstance(actual, str)
    assert actual == expected


def test_stylesheet_defines_every_listed_class_selector():
    css = erd_viewer_render.stylesheet()
    assert isinstance(css, str)
    selectors = _selector_text(css)
    for name in SELECTORS:
        pattern = r"\." + re.escape(name) + r"(?![\w-])"
        assert re.search(pattern, selectors), "missing selector ." + name