# hotdocs-criterion: sha256:3f97cf3b8200ad17e7038fb84df8546884e0fae10a5e20400fa3ac4a73d9cbc2
import copy

import pytest

import erd_viewer_render


ASSET = "static/viewer.js"
TOL = 1e-9


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def approx_equal(actual, expected):
    if isinstance(expected, bool) or expected is None or isinstance(expected, str):
        return actual == expected and type(actual) is type(expected)
    if isinstance(expected, (int, float)):
        if isinstance(actual, bool) or not isinstance(actual, (int, float)):
            return False
        return abs(actual - expected) <= TOL
    if isinstance(expected, list):
        if not isinstance(actual, list) or len(actual) != len(expected):
            return False
        return all(approx_equal(a, e) for a, e in zip(actual, expected))
    if isinstance(expected, dict):
        if not isinstance(actual, dict) or set(actual.keys()) != set(expected.keys()):
            return False
        return all(approx_equal(actual[k], expected[k]) for k in expected)
    return actual == expected


def make_node(node_id):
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


def make_layout():
    return {
        "positions": {
            "a": {"x": 0, "y": 0, "w": 240, "h": 72},
            "b": {"x": 360, "y": 100, "w": 240, "h": 72},
        },
        "routes": {},
        "width": 640,
        "height": 320,
    }


def make_data():
    return {
        "graph": {
            "nodes": [make_node("a"), make_node("b")],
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
            "keys": make_layout(),
            "all": make_layout(),
            "none": make_layout(),
        },
    }


V = {"w": 720, "h": 400}

EXPECTED_S0 = {
    "mode": "keys",
    "transform": {"scale": 1, "tx": 40, "ty": 40},
    "viewport": {"w": 720, "h": 400},
    "highlight": [],
    "visible": None,
}


@pytest.fixture
def run(asset_runner):
    return asset_runner(ASSET)


@pytest.fixture
def data():
    return make_data()


@pytest.fixture
def s0(run, data):
    return run("initialState", [data, V])


def test_initial_state(run, data):
    data_before = copy.deepcopy(data)
    v_before = copy.deepcopy(V)
    state = run("initialState", [data, V])
    assert approx_equal(state, EXPECTED_S0), state
    assert data == data_before
    assert V == v_before


TRANSFORM_CASES = [
    ({"type": "drag", "dx": 10, "dy": -5}, {"scale": 1, "tx": 50, "ty": 35}),
    ({"type": "wheel", "deltaY": -1, "x": 360, "y": 200}, {"scale": 1.1, "tx": 8, "ty": 24}),
    ({"type": "center", "id": "b"}, {"scale": 1, "tx": -120, "ty": 64}),
    ({"type": "center", "id": "zz"}, {"scale": 1, "tx": 40, "ty": 40}),
    ({"type": "fit", "ids": ["b", "zz"]}, {"scale": 2, "tx": -600, "ty": -72}),
    ({"type": "fit", "ids": ["zz"]}, {"scale": 1, "tx": 40, "ty": 40}),
    ({"type": "minimap", "x": 40, "y": 20}, {"scale": 1, "tx": 200, "ty": 120}),
]


@pytest.mark.parametrize("event,expected", TRANSFORM_CASES)
def test_reduce_transform(run, data, s0, event, expected):
    assert approx_equal(s0, EXPECTED_S0), s0
    s0_before = copy.deepcopy(s0)
    data_before = copy.deepcopy(data)
    event_before = copy.deepcopy(event)
    result = run("reduce", [s0, event, data])
    transform = field(result, "transform")
    for key in ("scale", "tx", "ty"):
        assert approx_equal(field(transform, key), expected[key]), (event, transform)
    assert s0 == s0_before
    assert data == data_before
    assert event == event_before


def test_wheel_clamped_at_max_scale(run, data, s0):
    state = copy.deepcopy(s0)
    state["transform"]["scale"] = 4
    state_before = copy.deepcopy(state)
    s0_before = copy.deepcopy(s0)
    result = run("reduce", [state, {"type": "wheel", "deltaY": -1, "x": 5, "y": 5}, data])
    transform = field(result, "transform")
    assert approx_equal(field(transform, "scale"), 4), transform
    assert approx_equal(field(transform, "tx"), 40), transform
    assert approx_equal(field(transform, "ty"), 40), transform
    assert state == state_before
    assert s0 == s0_before


def _with(base, key, value):
    out = copy.deepcopy(base)
    out[key] = value
    return out


STATE_CASES = [
    ({"type": "highlight", "ids": ["b", "a", "b"]}, _with(EXPECTED_S0, "highlight", ["a", "b"])),
    ({"type": "visible", "ids": ["b"]}, _with(EXPECTED_S0, "visible", ["b"])),
    ({"type": "visible", "ids": None}, _with(EXPECTED_S0, "visible", None)),
    ({"type": "columnMode", "mode": "all"}, _with(EXPECTED_S0, "mode", "all")),
    ({"type": "columnMode", "mode": "bogus"}, copy.deepcopy(EXPECTED_S0)),
    ({"type": "nope"}, copy.deepcopy(EXPECTED_S0)),
    ({"type": "resize", "w": 100, "h": 50}, _with(EXPECTED_S0, "viewport", {"w": 100, "h": 50})),
]


@pytest.mark.parametrize("event,expected", STATE_CASES)
def test_reduce_state_fields(run, data, s0, event, expected):
    assert approx_equal(s0, EXPECTED_S0), s0
    s0_before = copy.deepcopy(s0)
    data_before = copy.deepcopy(data)
    result = run("reduce", [s0, event, data])
    assert approx_equal(result, expected), (event, result)
    assert s0 == s0_before
    assert data == data_before


def test_s0_unchanged_after_every_call(run, data, s0):
    s0_before = copy.deepcopy(s0)
    for event, _ in TRANSFORM_CASES + STATE_CASES:
        run("reduce", [s0, event, data])
        assert s0 == s0_before
        assert approx_equal(s0, EXPECTED_S0)
    fresh = run("initialState", [data, V])
    assert approx_equal(fresh, EXPECTED_S0), fresh