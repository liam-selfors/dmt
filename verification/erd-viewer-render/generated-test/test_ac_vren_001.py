# hotdocs-criterion: sha256:48173570c969a5a937ae2ec00f017a8a0904e2ae36acafcf215cff83cc97536d
"""AC-VREN-001: fitTransform, visibleIds and minimapRect compute as Geometry states."""

import erd_viewer_render  # noqa: F401  (module under test; the asset lives beside it)


ASSET = "static/viewer.js"

L1 = {
    "positions": {
        "a": {"x": 0, "y": 0, "w": 240, "h": 72},
        "b": {"x": 1000, "y": 0, "w": 240, "h": 72},
        "c": {"x": -400, "y": 0, "w": 240, "h": 72},
    },
    "width": 640,
    "height": 480,
}

T1 = {"scale": 1, "tx": 0, "ty": 0}


def test_fit_transform(asset_runner):
    run = asset_runner(ASSET)
    first = run("fitTransform", [{"w": 1000, "h": 500}, {"w": 600, "h": 400}])
    second = run(
        "fitTransform",
        [{"x": 100, "y": 50, "w": 200, "h": 100}, {"w": 600, "h": 400}, 0],
    )
    assert first == {"scale": 0.52, "tx": 40, "ty": 70}
    assert second == {"scale": 2, "tx": -100, "ty": 0}


def test_visible_ids(asset_runner):
    run = asset_runner(ASSET)
    default_margin = run("visibleIds", [L1, T1, {"w": 800, "h": 600}])
    wide_margin = run("visibleIds", [L1, T1, {"w": 800, "h": 600}, 300])
    assert default_margin == ["a"]
    assert wide_margin == ["a", "b", "c"]


def test_minimap_rect(asset_runner):
    run = asset_runner(ASSET)
    result = run(
        "minimapRect",
        [L1, {"scale": 2, "tx": -100, "ty": -60}, {"w": 400, "h": 300}],
    )
    assert result == {"k": 0.25, "x": 12.5, "y": 7.5, "w": 50, "h": 37.5}