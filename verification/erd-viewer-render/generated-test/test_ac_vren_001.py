# hotdocs-criterion: sha256:11fdc0cad438e43f435e315158d1e4de5e4e3ebb7b4fd93410c9a3260e2b9d66
"""AC-VREN-001: viewer geometry exports of static/viewer.js compute as Geometry.md states."""

import erd_viewer_render  # noqa: F401  (component under test; asset is located from it)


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


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _as_dict(value, keys):
    return {k: field(value, k) for k in keys}


def test_fit_transform(asset_runner):
    run = asset_runner("static/viewer.js")

    first = run("fitTransform", [{"w": 1000, "h": 500}, {"w": 600, "h": 400}])
    assert _as_dict(first, ["scale", "tx", "ty"]) == {"scale": 0.52, "tx": 40, "ty": 70}
    assert set(first) == {"scale", "tx", "ty"}

    second = run(
        "fitTransform",
        [{"x": 100, "y": 50, "w": 200, "h": 100}, {"w": 600, "h": 400}, 0],
    )
    assert _as_dict(second, ["scale", "tx", "ty"]) == {"scale": 2, "tx": -100, "ty": 0}
    assert set(second) == {"scale", "tx", "ty"}


def test_visible_ids(asset_runner):
    run = asset_runner("static/viewer.js")

    assert run("visibleIds", [L1, T1, {"w": 800, "h": 600}]) == ["a"]
    assert run("visibleIds", [L1, T1, {"w": 800, "h": 600}, 300]) == ["a", "b", "c"]


def test_minimap_rect(asset_runner):
    run = asset_runner("static/viewer.js")
    keys = ["k", "ox", "oy", "x", "y", "w", "h"]

    first = run(
        "minimapRect",
        [L1, {"scale": 2, "tx": -100, "ty": -60}, {"w": 400, "h": 300}],
    )
    assert set(first) == set(keys)
    assert _as_dict(first, keys) == {
        "k": 0.25, "ox": 0, "oy": 0, "x": 12.5, "y": 7.5, "w": 50, "h": 37.5,
    }

    second = run(
        "minimapRect",
        [L1, {"scale": 1, "tx": 320, "ty": 0}, {"w": 1280, "h": 480}],
    )
    assert set(second) == set(keys)
    assert _as_dict(second, keys) == {
        "k": 0.125, "ox": 40, "oy": 30, "x": 0, "y": 30, "w": 160, "h": 60,
    }