# hotdocs-criterion: sha256:d1b8130eb752a8e400b8bfea4bcd1188f9895875c724a52defd92cf528d5a4cd
"""AC-VREN-002: markup helpers of the viewer asset return the exact strings
that interface/data/Markup.md states."""

import pytest

import erd_viewer_render  # noqa: F401  (component under test; asset is run via asset_runner)


ASSET = "static/viewer.js"


@pytest.fixture
def run(asset_runner):
    return asset_runner(ASSET)


def test_area_color_for_named_area(run):
    assert run("areaColor", ["sales"]) == "hsl(32, 55%, 92%)"


def test_area_color_for_null(run):
    assert run("areaColor", [None]) == "#ffffff"


def test_change_class_added(run):
    assert run("changeClass", ["added"]) == "chg-added"


def test_change_class_dropped(run):
    assert run("changeClass", ["dropped"]) == "chg-dropped"


def test_change_class_null(run):
    assert run("changeClass", [None]) == ""


def test_escape_xml(run):
    assert (
        run("escapeXml", ["a<b & \"c\" 'd'>"])
        == "a&lt;b &amp; &quot;c&quot; &#39;d&#39;&gt;"
    )


def test_crow_foot_right_many_not_optional(run):
    assert (
        run("crowFoot", [100, 50, "right", "many", False])
        == "M 112 50 L 100 44 M 112 50 L 100 50 M 112 50 L 100 56"
    )


def test_crow_foot_top_one_optional(run):
    assert (
        run("crowFoot", [100, 50, "top", "one", True])
        == "M 106 42 L 94 42 M 104 30 A 4 4 0 1 0 96 30 A 4 4 0 1 0 104 30"
    )