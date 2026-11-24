# hotdocs-criterion: sha256:a19971b8089bd6fab808548c2ba126dfa39737d05a0b34de28048b7963774e90
import pytest

import erd_viewer_render


ASSET = "static/viewer.js"


@pytest.fixture
def run(asset_runner):
    return asset_runner(ASSET)


@pytest.mark.parametrize(
    "export, args, expected",
    [
        ("areaColor", ["sales"], "hsl(32, 55%, 92%)"),
        ("areaColor", [None], "#ffffff"),
        ("changeClass", ["added"], "chg-added"),
        ("changeClass", ["dropped"], "chg-dropped"),
        ("changeClass", [None], ""),
        (
            "escapeXml",
            ["a<b & \"c\" 'd'>"],
            "a&lt;b &amp; &quot;c&quot; &#39;d&#39;&gt;",
        ),
    ],
)
def test_markup_helpers_return_exact_strings(run, export, args, expected):
    assert run(export, args) == expected


@pytest.mark.parametrize(
    "args, expected",
    [
        (
            [100, 50, "right", "many", False],
            "M 112 50 L 100 44 M 112 50 L 100 50 M 112 50 L 100 56",
        ),
        (
            [100, 50, "top", "one", True],
            "M 106 42 L 94 42 M 104 30 A 4 4 0 1 0 96 30 A 4 4 0 1 0 104 30",
        ),
    ],
)
def test_crow_foot_returns_exact_paths(run, args, expected):
    assert run("crowFoot", args) == expected