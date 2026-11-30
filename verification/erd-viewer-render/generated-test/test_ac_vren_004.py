# hotdocs-criterion: sha256:c87ac3600349c1c4003f869d949a377870c45dfc44fc13911a13aaa848e66f01
import copy
import math

import pytest

import erd_viewer_render  # noqa: F401  (module under test; the asset lives beside it)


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
        "package": "shop",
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


def _data():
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
            "packages": ["shop"],
        },
        "layouts": {"keys": _layout(), "all": _layout(), "none": _layout()},
    }


VIEWPORT = {"w": 720, "h": 400}


def _close(actual, expected):
    if isinstance(expected, bool) or expected is None or isinstance(expected, str):
        return actual == expected and type(actual) is type(expected) or (
            actual == expected and not isinstance(expected, bool)
        )
    if isinstance(expected, (int, float)):
        if isinstance(actual, bool) or not isinstance(actual, (int, float)):
            return False
        return math.isclose(actual, expected, rel_tol=0, abs_tol=TOL)
    if isinstance(expected, dict):
        return (
            isinstance(actual, dict)
            and set(actual.keys()) == set(expected.keys())
            and all(_close(actual[k], expected[k]) for k in expected)
        )
    if isinstance(expected, list):
        return (
            isinstance(actual, list)
            and len(actual) == len(expected)
            and all(_close(x, y) for x, y in zip(actual, expected))
        )
    return actual == expected


def _assert_close(actual, expected):
    assert _close(actual, expected), "got " + repr(actual) + ", expected " + repr(expected)


def _transform(state):
    return field(state, "transform")


@pytest.fixture
def ctx(asset_runner):
    run = asset_runner(ASSET)
    data = _data()
    s0 = run("initialState", [data, dict(VIEWPORT)])
    return run, data, s0


S0_EXPECTED = {
    "mode": "keys",
    "transform": {"scale": 1, "tx": 40, "ty": 40},
    "viewport": {"w": 720, "h": 400},
    "highlight": [],
    "visible": None,
    "fitted": True,
}


def test_initial_state(ctx):
    _run, _data_, s0 = ctx
    _assert_close(s0, S0_EXPECTED)


def _reduce(run, state, event, data):
    before = copy.deepcopy(state)
    data_before = copy.deepcopy(data)
    result = run("reduce", [state, event, data])
    assert state == before
    assert data == data_before
    return result


def test_transform_events(ctx):
    run, data, s0 = ctx
    s0_copy = copy.deepcopy(s0)

    r = _reduce(run, s0, {"type": "drag", "dx": 10, "dy": -5}, data)
    _assert_close(_transform(r), {"scale": 1, "tx": 50, "ty": 35})

    r = _reduce(run, s0, {"type": "wheel", "deltaY": -1, "x": 360, "y": 200}, data)
    _assert_close(_transform(r), {"scale": 1.1, "tx": 8, "ty": 24})

    r = _reduce(run, s0, {"type": "center", "id": "b"}, data)
    _assert_close(_transform(r), {"scale": 1, "tx": -120, "ty": 64})

    r = _reduce(run, s0, {"type": "center", "id": "zz"}, data)
    _assert_close(_transform(r), field(s0, "transform"))

    r = _reduce(run, s0, {"type": "fit", "ids": ["b", "zz"]}, data)
    _assert_close(_transform(r), {"scale": 2, "tx": -600, "ty": -72})

    r = _reduce(run, s0, {"type": "fit", "ids": ["zz"]}, data)
    _assert_close(_transform(r), field(s0, "transform"))

    r = _reduce(run, s0, {"type": "minimap", "x": 40, "y": 20}, data)
    _assert_close(_transform(r), {"scale": 1, "tx": 200, "ty": 120})

    assert s0 == s0_copy


def test_wheel_clamped_at_max_scale(ctx):
    run, data, s0 = ctx
    state = copy.deepcopy(s0)
    state["transform"]["scale"] = 4
    r = _reduce(run, state, {"type": "wheel", "deltaY": -1, "x": 5, "y": 5}, data)
    _assert_close(_transform(r), {"scale": 4, "tx": 40, "ty": 40})


def test_highlight_and_visible(ctx):
    run, data, s0 = ctx
    r = _reduce(run, s0, {"type": "highlight", "ids": ["b", "a", "b"]}, data)
    assert field(r, "highlight") == ["a", "b"]
    r = _reduce(run, s0, {"type": "visible", "ids": ["b"]}, data)
    assert field(r, "visible") == ["b"]
    r = _reduce(run, s0, {"type": "visible", "ids": None}, data)
    assert field(r, "visible") is None


def test_column_mode_unknown_and_resize(ctx):
    run, data, s0 = ctx
    s0_copy = copy.deepcopy(s0)

    r = _reduce(run, s0, {"type": "columnMode", "mode": "all"}, data)
    assert field(r, "mode") == "all"

    r = _reduce(run, s0, {"type": "columnMode", "mode": "bogus"}, data)
    _assert_close(r, s0_copy)

    r = _reduce(run, s0, {"type": "nope"}, data)
    _assert_close(r, s0_copy)

    r = _reduce(run, s0, {"type": "resize", "w": 360, "h": 200}, data)
    _assert_close(field(r, "viewport"), {"w": 360, "h": 200})
    _assert_close(_transform(r), {"scale": 0.375, "tx": 60, "ty": 40})

    assert s0 == s0_copy


def test_fitted_flag(ctx):
    run, data, s0 = ctx
    s0_copy = copy.deepcopy(s0)
    events = [
        {"type": "drag", "dx": 10, "dy": -5},
        {"type": "wheel", "deltaY": -1, "x": 360, "y": 200},
        {"type": "minimap", "x": 40, "y": 20},
        {"type": "center", "id": "b"},
        {"type": "fit", "ids": ["b"]},
    ]
    for event in events:
        r = _reduce(run, s0, event, data)
        assert field(r, "fitted") is False, repr(event)
        refit = _reduce(run, r, {"type": "fit"}, data)
        assert field(refit, "fitted") is True, repr(event)
        _assert_close(_transform(refit), {"scale": 1, "tx": 40, "ty": 40})

    dragged = _reduce(run, s0, {"type": "drag", "dx": 10, "dy": -5}, data)
    r = _reduce(run, dragged, {"type": "resize", "w": 360, "h": 200}, data)
    _assert_close(field(r, "viewport"), {"w": 360, "h": 200})
    _assert_close(_transform(r), {"scale": 1, "tx": 50, "ty": 35})
    assert field(r, "fitted") is False

    assert s0 == s0_copy
    _assert_close(s0, S0_EXPECTED)