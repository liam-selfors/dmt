# hotdocs-criterion: sha256:026f6aba45038cc43d2f5ae515d50eede201706ba3e757a4e43da5e0437f1542
import erd_viewer_render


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


def _numbers_equal(actual, expected):
    assert isinstance(actual, dict), actual
    assert set(actual.keys()) == set(expected.keys()), actual
    for key, value in expected.items():
        assert actual[key] == value, (key, actual)


def test_fit_transform(asset_runner):
    run = asset_runner("static/viewer.js")
    first = run("fitTransform", [{"w": 1000, "h": 500}, {"w": 600, "h": 400}])
    _numbers_equal(first, {"scale": 0.52, "tx": 40, "ty": 70})
    second = run(
        "fitTransform",
        [{"x": 100, "y": 50, "w": 200, "h": 100}, {"w": 600, "h": 400}, 0],
    )
    _numbers_equal(second, {"scale": 2, "tx": -100, "ty": 0})


def test_visible_ids(asset_runner):
    run = asset_runner("static/viewer.js")
    default_margin = run("visibleIds", [L1, T1, {"w": 800, "h": 600}])
    assert default_margin == ["a"]
    wide_margin = run("visibleIds", [L1, T1, {"w": 800, "h": 600}, 300])
    assert wide_margin == ["a", "b", "c"]


def test_minimap_rect(asset_runner):
    run = asset_runner("static/viewer.js")
    result = run(
        "minimapRect",
        [L1, {"scale": 2, "tx": -100, "ty": -60}, {"w": 400, "h": 300}],
    )
    _numbers_equal(result, {"k": 0.25, "x": 12.5, "y": 7.5, "w": 50, "h": 37.5})