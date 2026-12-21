# hotdocs-criterion: sha256:368fc81c1ca76ede076a1de9c5457d3f45c04f370cc14bb0811768cd3ed8e77b
"""AC-VINT-008: asset_text() equals gen/erd-viewer-interact/static/explorer.js read as UTF-8.

Covers: R-VINT-004
"""

from pathlib import Path

import erd_viewer_interact


def _asset_path():
    module_file = Path(erd_viewer_interact.__file__).resolve()
    gen = next(p for p in module_file.parents if p.name == "gen")
    return gen / "erd-viewer-interact" / "static" / "explorer.js"


def test_asset_text_equals_explorer_js_utf8_text():
    path = _asset_path()
    assert path.is_file(), "expected asset at " + str(path)

    expected = path.read_bytes().decode("utf-8")

    actual = erd_viewer_interact.asset_text()

    assert isinstance(actual, str)
    assert actual == expected


def test_asset_text_is_stable_across_calls():
    path = _asset_path()
    expected = path.read_bytes().decode("utf-8")

    first = erd_viewer_interact.asset_text()
    second = erd_viewer_interact.asset_text()

    assert first == expected
    assert second == expected