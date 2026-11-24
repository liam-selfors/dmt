# hotdocs-criterion: sha256:91354db89ab223bd2ca6d80562c24f0c6d07cee058652d575650eedd467a26de
"""AC-VINT-008: asset_text() returns the text of static/explorer.js unchanged."""

from pathlib import Path

import erd_viewer_interact


def _asset_path():
    module_file = Path(erd_viewer_interact.__file__).resolve()
    gen = next(p for p in module_file.parents if p.name == "gen")
    return gen / "erd-viewer-interact" / "static" / "explorer.js"


def test_asset_text_equals_explorer_js_file_text():
    path = _asset_path()
    assert path.is_file(), "asset file missing: " + str(path)
    expected = path.read_bytes().decode("utf-8")

    result = erd_viewer_interact.asset_text()

    assert isinstance(result, str)
    assert result == expected


def test_asset_text_is_stable_across_calls():
    expected = _asset_path().read_bytes().decode("utf-8")
    first = erd_viewer_interact.asset_text()
    second = erd_viewer_interact.asset_text()
    assert first == expected
    assert second == expected