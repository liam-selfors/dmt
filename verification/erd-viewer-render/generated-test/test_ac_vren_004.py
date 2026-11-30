# hotdocs-criterion: sha256:7800590a3610d79bc2e152ccd66575f3931742c40de8fab78f3ea6d0f5d8b636
import copy
import math

import pytest

import erd_viewer_render


ASSET = "static/viewer.js"
TOL = 1e-9


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _layout():
    return {
        "positions": {
            "a": {"x": 0, "y": 0, "w": 240, "h": 72},
            "b": {"x": 360, "y": 100, "w": 240, "h": 72},
        },
        "routes": {},
        "width": 640,
        "height": 320,
    }


def _node(node_id):
    return {
        "id": node_id,
        "name": node_id,
        "schema": "core",
        "database": None,
        "package": "p",
        "resource_type": "entity",
        "relation_key": "core." + node_id,
        "subject_area": None,
        "tags": [],
        "owner": None,
        "description": "",
        "columns": [],
        "change": None,
        "dbt": {"sources": [], "models": []},
    }


def make_data():
    return {
        "graph": {
            "nodes": [_node("a"), _node("b")],
            "edges": [
                {
                    "id": "a|fk_a_b",
                    "source": "a",
                    "target": "b",
                    "name": "fk_a_b",
                    "columns": ["b_id"],
                    "referenced_columns": ["id"],
                    "cardinality": "many_to_one",
                    "optional": False,
                    "mode": None,
                    "change": None,
                }
            ],
            "subject_areas": [],
            "schemas": ["core"],
            "packages": ["p"],
        },
        "layouts": {"keys": _layout(), "all": _layout(), "none": _layout()},
    }


V = {"w": 720, "h": 400}


def approx_equal(actual, expected):
    if isinstance(expected, bool) or expected is None or isinstance(expected, str):
        return actual == expected and type(actual) is type(expected) if isinstance(expected, bool) else actual == expected
    if isinstance(expected, (int, float)):
        if isinstance(actual, bool) or not isinstance(actual, (int, float)):
            return False
        return math.isclose(actual, expected, rel_tol=0.0, abs_tol=TOL)
    if isinstance(expected, dict):
        if not isinstance(actual, dict) or set(actual.keys()) != set(expected.keys()):
            return False
        return all(approx_equal(actual[k], expected[k]) for k in expected)
    if isinstance(expected, list):
        if not isinstance(actual, list) or len(actual) != len(expected):
            return False
        return all(approx_equal(a, e) for a, e in zip(actual, expected))
    return actual == expected


def assert_transform(state, scale, tx, ty):
    t = field(state, "transform")
    assert approx_equal(field(t, "scale"), scale), t
    assert approx_equal(field(t, "tx"), tx), t
    assert approx_equal(field(t, "ty"), ty), t


@pytest.fixture
def env(asset_runner):
    run = asset_runner(ASSET)
    D = make_data()
    S0 = run("initialState", [D, copy.deepcopy(V)])
    S0_copy = copy.deepcopy(S0)
    D_copy = copy.deepcopy(D)

    def reduce(state, event):
        before_state = copy.deepcopy(state)
        before_event = copy.deepcopy(event)
        result = run("reduce", [state, event, D])
        assert state == before_state
        assert event == before_event
        assert D == D_copy
        assert S0 == S0_copy
        return result

    return run, D, S0, S0_copy, reduce


def test_initial_state(env):
    run, D, S0, S0_copy, reduce = env
    expected = {
        "mode": "keys",
        "transform": {"scale": 1, "tx": 40, "ty": 40},
        "viewport": {"w": 720, "h": 400},
        "highlight": [],
        "visible": None,
        "fitted": True,
    }
    assert approx_equal(S0, expected), S0
    assert D == make_data()


def test_drag(env):
    run, D, S0, S0_copy, reduce = env
    r = reduce(S0, {"type": "drag", "dx": 10, "dy": -5})
    assert_transform(r, 1, 50, 35)


def test_wheel(env):
    run, D, S0, S0_copy, reduce = env
    r = reduce(S0, {"type": "wheel", "deltaY": -1, "x": 360, "y": 200})
    assert_transform(r, 1.1, 8, 24)


def test_center(env):
    run, D, S0, S0_copy, reduce = env
    r = reduce(S0, {"type": "center", "id": "b"})
    assert_transform(r, 1, -120, 64)
    r2 = reduce(S0, {"type": "center", "id": "zz"})
    assert_transform(r2, 1, 40, 40)


def test_fit_ids(env):
    run, D, S0, S0_copy, reduce = env
    r = reduce(S0, {"type": "fit", "ids": ["b", "zz"]})
    assert_transform(r, 2, -600, -72)
    r2 = reduce(S0, {"type": "fit", "ids": ["zz"]})
    assert approx_equal(field(r2, "transform"), field(S0, "transform"))


def test_minimap(env):
    run, D, S0, S0_copy, reduce = env
    r = reduce(S0, {"type": "minimap", "x": 40, "y": 20})
    assert_transform(r, 1, 220, 220)


def test_wheel_clamped_at_max_scale(env):
    run, D, S0, S0_copy, reduce = env
    s = copy.deepcopy(S0)
    s["transform"]["scale"] = 4
    r = reduce(s, {"type": "wheel", "deltaY": -1, "x": 5, "y": 5})
    assert_transform(r, 4, 40, 40)


def test_highlight_and_visible(env):
    run, D, S0, S0_copy, reduce = env
    r = reduce(S0, {"type": "highlight", "ids": ["b", "a", "b"]})
    assert field(r, "highlight") == ["a", "b"]
    r = reduce(S0, {"type": "visible", "ids": ["b"]})
    assert field(r, "visible") == ["b"]
    r = reduce(S0, {"type": "visible", "ids": None})
    assert field(r, "visible") is None


def test_column_mode_unknown_and_resize(env):
    run, D, S0, S0_copy, reduce = env
    r = reduce(S0, {"type": "columnMode", "mode": "all"})
    assert field(r, "mode") == "all"
    r = reduce(S0, {"type": "columnMode", "mode": "bogus"})
    assert approx_equal(r, S0_copy), r
    r = reduce(S0, {"type": "nope"})
    assert approx_equal(r, S0_copy), r
    r = reduce(S0, {"type": "resize", "w": 360, "h": 200})
    assert field(r, "viewport") == {"w": 360, "h": 200}
    assert_transform(r, 0.375, 60, 40)


def test_fitted_flag(env):
    run, D, S0, S0_copy, reduce = env
    events = [
        {"type": "drag", "dx": 10, "dy": -5},
        {"type": "wheel", "deltaY": -1, "x": 360, "y": 200},
        {"type": "minimap", "x": 40, "y": 20},
        {"type": "center", "id": "b"},
        {"type": "fit", "ids": ["b"]},
    ]
    results = []
    for e in events:
        r = reduce(S0, e)
        assert field(r, "fitted") is False, e
        results.append(r)
        refit = reduce(r, {"type": "fit"})
        assert field(refit, "fitted") is True, e
        assert_transform(refit, 1, 40, 40)

    dragged = results[0]
    r = reduce(dragged, {"type": "resize", "w": 360, "h": 200})
    assert field(r, "viewport") == {"w": 360, "h": 200}
    assert_transform(r, 1, 50, 35)
    assert field(r, "fitted") is False


def test_s0_unchanged(env):
    run, D, S0, S0_copy, reduce = env
    events = [
        {"type": "drag", "dx": 10, "dy": -5},
        {"type": "wheel", "deltaY": -1, "x": 360, "y": 200},
        {"type": "center", "id": "b"},
        {"type": "center", "id": "zz"},
        {"type": "fit", "ids": ["b", "zz"]},
        {"type": "fit", "ids": ["zz"]},
        {"type": "fit"},
        {"type": "minimap", "x": 40, "y": 20},
        {"type": "highlight", "ids": ["b", "a", "b"]},
        {"type": "visible", "ids": ["b"]},
        {"type": "visible", "ids": None},
        {"type": "columnMode", "mode": "all"},
        {"type": "columnMode", "mode": "bogus"},
        {"type": "nope"},
        {"type": "resize", "w": 360, "h": 200},
    ]
    for e in events:
        reduce(S0, e)
        assert S0 == S0_copy, e
    assert approx_equal(
        S0,
        {
            "mode": "keys",
            "transform": {"scale": 1, "tx": 40, "ty": 40},
            "viewport": {"w": 720, "h": 400},
            "highlight": [],
            "visible": None,
            "fitted": True,
        },
    )