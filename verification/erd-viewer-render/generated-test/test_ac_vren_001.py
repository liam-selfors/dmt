# hotdocs-criterion: sha256:3832a209d600f14f995b28c69b5e8b413bd0817f141ad39b8ebb6c4154cf9331
"""AC-VREN-001: fitTransform, visibleIds and minimapRect compute as Geometry.md states."""

import pytest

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


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def assert_numbers(actual, expected):
    assert isinstance(actual, dict), actual
    assert sorted(actual.keys()) == sorted(expected.keys()), actual
    for key, want in expected.items():
        got = field(actual, key)
        assert isinstance(got, (int, float)) and not isinstance(got, bool), (key, got)
        assert got == pytest.approx(want, rel=1e-12, abs=1e-12), (key, got, want)


def test_fit_transform(asset_runner):
    run = asset_runner(ASSET)
    first = run("fitTransform", [{"w": 1000, "h": 500}, {"w": 600, "h": 400}])
    assert_numbers(first, {"scale": 0.52, "tx": 40, "ty": 70})
    second = run(
        "fitTransform",
        [{"x": 100, "y": 50, "w": 200, "h": 100}, {"w": 600, "h": 400}, 0],
    )
    assert_numbers(second, {"scale": 2, "tx": -100, "ty": 0})


def test_visible_ids(asset_runner):
    run = asset_runner(ASSET)
    assert run("visibleIds", [L1, T1, {"w": 800, "h": 600}]) == ["a"]
    assert run("visibleIds", [L1, T1, {"w": 800, "h": 600}, 300]) == ["a", "b", "c"]


def test_minimap_rect(asset_runner):
    run = asset_runner(ASSET)
    first = run(
        "minimapRect",
        [L1, {"scale": 2, "tx": -100, "ty": -60}, {"w": 400, "h": 300}],
    )
    assert_numbers(
        first,
        {"k": 0.25, "ox": 0, "oy": 0, "x": 12.5, "y": 7.5, "w": 50, "h": 37.5},
    )
    second = run(
        "minimapRect",
        [L1, {"scale": 1, "tx": 320, "ty": 0}, {"w": 1280, "h": 480}],
    )
    assert_numbers(
        second,
        {"k": 0.125, "ox": 40, "oy": 30, "x": 0, "y": 30, "w": 160, "h": 60},
    )