# hotdocs-criterion: sha256:cff8b60061e930f35b32a0dda9c58a6acf58264d3100830e654ae4ff80e22264
"""AC-VINT-008: asset_text() returns the text of static/explorer.js unchanged (R-VINT-004)."""

from pathlib import Path

import erd_viewer_interact


def _asset_path():
    module_file = Path(erd_viewer_interact.__file__).resolve()
    gen = next(p for p in module_file.parents if p.name == "gen")
    return gen / "erd-viewer-interact" / "static" / "explorer.js"


def test_asset_text_equals_explorer_js_file_text():
    path = _asset_path()
    assert path.is_file(), "asset file missing: " + repr(str(path))

    expected = path.read_bytes().decode("utf-8")

    result = erd_viewer_interact.asset_text()

    assert isinstance(result, str)
    assert result == expected


def test_asset_text_is_stable_across_calls():
    first = erd_viewer_interact.asset_text()
    second = erd_viewer_interact.asset_text()
    assert first == second
    assert first == _asset_path().read_bytes().decode("utf-8")