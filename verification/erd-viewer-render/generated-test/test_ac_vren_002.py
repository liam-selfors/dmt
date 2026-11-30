# hotdocs-criterion: sha256:cc790245159e68941c9648619051084f48e96c81df26409d34df80756f5380fb
"""AC-VREN-002: areaColor, changeClass, escapeXml and crowFoot return the exact
strings interface/data/Markup.md states."""

import pytest

import erd_viewer_render  # noqa: F401  (module under test; the asset ships beside it)


ASSET = "static/viewer.js"


@pytest.fixture
def run(asset_runner):
    return asset_runner(ASSET)


def test_area_color_named_subject_area(run):
    # sum of char codes of "sales" = 536; 536 * 37 = 19832; 19832 mod 360 = 32
    assert run("areaColor", ["sales"]) == "hsl(32, 55%, 92%)"


def test_area_color_null(run):
    assert run("areaColor", [None]) == "#ffffff"


def test_change_class_added(run):
    assert run("changeClass", ["added"]) == "chg-added"


def test_change_class_dropped(run):
    assert run("changeClass", ["dropped"]) == "chg-dropped"


def test_change_class_null(run):
    assert run("changeClass", [None]) == ""


def test_escape_xml_all_special_characters(run):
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