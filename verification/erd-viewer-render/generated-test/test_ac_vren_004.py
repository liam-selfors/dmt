# hotdocs-criterion: sha256:ce2928868551fbca53e82cf40d7fe980de0b75c51e88a17091297760a9f44c92
"""AC-VREN-004: initialState and reduce return the documented states (R-VREN-003)."""

import copy

import pytest

import erd_viewer_render  # noqa: F401  (component under test; the asset is driven via asset_runner)


TOL = 1e-9


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def close(actual, expected):
    """Deep equality with numbers compared within 1e-9."""
    if isinstance(expected, bool) or expected is None or isinstance(expected, str):
        return actual == expected and type(actual) is type(expected) or (
            expected is None and actual is None
        )
    if isinstance(expected, (int, float)):
        if isinstance(actual, bool) or not isinstance(actual, (int, float)):
            return False
        return abs(actual - expected) <= TOL
    if isinstance(expected, dict):
        if not isinstance(actual, dict) or set(actual.keys()) != set(expected.keys()):
            return False
        return all(close(actual[k], expected[k]) for k in expected)
    if isinstance(expected, list):
        if not isinstance(actual, list) or len(actual) != len(expected):
            return False
        return all(close(a, e) for a, e in zip(actual, expected))
    return actual == expected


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


def _layout(mode):
    return {
        "direction": "LR",
        "column_mode": mode,
        "positions": {
            "a": {"x": 0, "y": 0, "w": 240, "h": 72},
            "b": {"x": 360, "y": 100, "w": 240, "h": 72},
        },
        "routes": {},
        "width": 640,
        "height": 320,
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
        "layouts": {
            "keys": _layout("keys"),
            "all": _layout("all"),
            "none": _layout("none"),
        },
    }


V = {"w": 720, "h": 400}

S0_EXPECTED = {
    "mode": "keys",
    "transform": {"scale": 1, "tx": 40, "ty": 40},
    "viewport": {"w": 720, "h": 400},
    "highlight": [],
    "visible": None,
    "fitted": True,
}


@pytest.fixture
def run(asset_runner):
    return asset_runner("static/viewer.js")


def _transform(state):
    t = field(state, "transform")
    return {
        "scale": field(t, "scale"),
        "tx": field(t, "tx"),
        "ty": field(t, "ty"),
    }


def test_initial_state_and_reduce(run):
    D = _data()
    D_copy = copy.deepcopy(D)
    V_copy = copy.deepcopy(V)

    S0 = run("initialState", [D, V])
    assert close(S0, S0_EXPECTED), S0
    S0_snapshot = copy.deepcopy(S0)

    def reduce(state, event):
        before_state = copy.deepcopy(state)
        before_event = copy.deepcopy(event)
        result = run("reduce", [state, event, D])
        assert state == before_state
        assert event == before_event
        assert D == D_copy
        return result

    # Transforms
    cases = [
        ({"type": "drag", "dx": 10, "dy": -5}, {"scale": 1, "tx": 50, "ty": 35}),
        ({"type": "wheel", "deltaY": -1, "x": 360, "y": 200}, {"scale": 1.1, "tx": 8, "ty": 24}),
        ({"type": "center", "id": "b"}, {"scale": 1, "tx": -120, "ty": 64}),
        ({"type": "center", "id": "zz"}, {"scale": 1, "tx": 40, "ty": 40}),
        ({"type": "fit", "ids": ["b", "zz"]}, {"scale": 2, "tx": -600, "ty": -72}),
        ({"type": "fit", "ids": ["zz"]}, {"scale": 1, "tx": 40, "ty": 40}),
        ({"type": "minimap", "x": 40, "y": 20}, {"scale": 1, "tx": 220, "ty": 220}),
    ]
    for event, expected in cases:
        result = reduce(S0, event)
        assert close(_transform(result), expected), (event, result)

    # Zoom clamped at scale 4
    S4 = copy.deepcopy(S0)
    S4["transform"] = {"scale": 4, "tx": 40, "ty": 40}
    result = reduce(S4, {"type": "wheel", "deltaY": -1, "x": 5, "y": 5})
    assert close(_transform(result), {"scale": 4, "tx": 40, "ty": 40}), result

    # Highlight / visible
    result = reduce(S0, {"type": "highlight", "ids": ["b", "a", "b"]})
    assert field(result, "highlight") == ["a", "b"]
    result = reduce(S0, {"type": "visible", "ids": ["b"]})
    assert field(result, "visible") == ["b"]
    result = reduce(S0, {"type": "visible", "ids": None})
    assert field(result, "visible") is None

    # Column mode, unknown events
    result = reduce(S0, {"type": "columnMode", "mode": "all"})
    assert field(result, "mode") == "all"
    result = reduce(S0, {"type": "columnMode", "mode": "bogus"})
    assert close(result, S0_EXPECTED), result
    result = reduce(S0, {"type": "nope"})
    assert close(result, S0_EXPECTED), result

    # Resize while fitted refits
    result = reduce(S0, {"type": "resize", "w": 360, "h": 200})
    assert close(field(result, "viewport"), {"w": 360, "h": 200}), result
    assert close(_transform(result), {"scale": 0.375, "tx": 60, "ty": 40}), result

    # fitted flag
    unfitting = [
        {"type": "drag", "dx": 10, "dy": -5},
        {"type": "wheel", "deltaY": -1, "x": 360, "y": 200},
        {"type": "minimap", "x": 40, "y": 20},
        {"type": "center", "id": "b"},
        {"type": "fit", "ids": ["b"]},
    ]
    for event in unfitting:
        moved = reduce(S0, event)
        assert field(moved, "fitted") is False, (event, moved)
        refit = reduce(moved, {"type": "fit"})
        assert field(refit, "fitted") is True, (event, refit)
        assert close(_transform(refit), {"scale": 1, "tx": 40, "ty": 40}), (event, refit)

    dragged = reduce(S0, {"type": "drag", "dx": 10, "dy": -5})
    resized = reduce(dragged, {"type": "resize", "w": 360, "h": 200})
    assert close(_transform(resized), {"scale": 1, "tx": 50, "ty": 35}), resized
    assert close(field(resized, "viewport"), {"w": 360, "h": 200}), resized

    # S0 unchanged after every call
    assert S0 == S0_snapshot
    assert close(S0, S0_EXPECTED)
    assert D == D_copy
    assert V == V_copy