# hotdocs-criterion: sha256:bcfd8048b0e98880021fdc33c8a5b5471c14552b360ddf2560efef3f52b77607
"""AC-VREN-002: areaColor, changeClass, escapeXml and crowFoot return the exact strings of Markup.md."""

import erd_viewer_render  # noqa: F401

ASSET = "static/viewer.js"


def test_area_color_change_class_and_escape_xml(asset_runner):
    run = asset_runner(ASSET)

    assert run("areaColor", ["sales"]) == "hsl(32, 55%, 92%)"
    assert run("areaColor", [None]) == "#ffffff"
    assert run("changeClass", ["added"]) == "chg-added"
    assert run("changeClass", ["dropped"]) == "chg-dropped"
    assert run("changeClass", [None]) == ""
    assert (
        run("escapeXml", ["a<b & \"c\" 'd'>"])
        == "a&lt;b &amp; &quot;c&quot; &#39;d&#39;&gt;"
    )


def test_crow_foot_paths(asset_runner):
    run = asset_runner(ASSET)

    assert (
        run("crowFoot", [100, 50, "right", "many", False])
        == "M 112 50 L 100 44 M 112 50 L 100 50 M 112 50 L 100 56"
    )
    assert (
        run("crowFoot", [100, 50, "top", "one", True])
        == "M 106 42 L 94 42 M 104 30 A 4 4 0 1 0 96 30 A 4 4 0 1 0 104 30"
    )