# hotdocs-criterion: sha256:d4553c52243f99f7b9c4e169c0f299fee5cfff5d55da1353519ee9bb0d3480cf
import copy

import pytest

import erd_viewer_render


ASSET = "static/viewer.js"
TOL = 1e-9


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def assert_close(actual, expected, path="$"):
    if isinstance(expected, bool) or expected is None or isinstance(expected, str):
        assert actual == expected, path + ": " + repr(actual) + " != " + repr(expected)
    elif isinstance(expected, (int, float)):
        assert isinstance(actual, (int, float)) and not isinstance(actual, bool), (
            path + ": " + repr(actual) + " is not a number"
        )
        assert abs(actual - expected) <= TOL, path + ": " + repr(actual) + " != " + repr(expected)
    elif isinstance(expected, list):
        assert isinstance(actual, list), path + ": " + repr(actual) + " is not a list"
        assert len(actual) == len(expected), path + ": " + repr(actual) + " != " + repr(expected)
        for i, (a, e) in enumerate(zip(actual, expected)):
            assert_close(a, e, path + "[" + str(i) + "]")
    elif isinstance(expected, dict):
        if isinstance(actual, dict):
            assert set(actual.keys()) == set(expected.keys()), (
                path + ": keys " + repr(sorted(actual.keys())) + " != " + repr(sorted(expected.keys()))
            )
        for k, e in expected.items():
            assert_close(field(actual, k), e, path + "." + k)
    else:
        assert actual == expected, path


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


def make_layout(column_mode):
    return {
        "direction": "LR",
        "column_mode": column_mode,
        "positions": {
            "a": {"x": 0, "y": 0, "w": 240, "h": 72},
            "b": {"x": 360, "y": 100, "w": 240, "h": 72},
        },
        "routes": {},
        "width": 640,
        "height": 320,
    }


def make_data():
    graph = {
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
    }
    return {
        "graph": graph,
        "layouts": {
            "keys": make_layout("keys"),
            "all": make_layout("all"),
            "none": make_layout("none"),
        },
    }


EXPECTED_S0 = {
    "mode": "keys",
    "transform": {"scale": 1, "tx": 40, "ty": 40},
    "viewport": {"w": 720, "h": 400},
    "highlight": [],
    "visible": None,
}


@pytest.fixture
def setup(asset_runner):
    run = asset_runner(ASSET)
    data = make_data()
    viewport = {"w": 720, "h": 400}
    data_before = copy.deepcopy(data)
    viewport_before = copy.deepcopy(viewport)
    s0 = run("initialState", [data, viewport])
    assert data == data_before
    assert viewport == viewport_before
    return run, data, s0


def test_initial_state(setup):
    run, data, s0 = setup
    assert_close(s0, EXPECTED_S0)


def reduce_checked(run, s0, event, data):
    s0_before = copy.deepcopy(s0)
    data_before = copy.deepcopy(data)
    event_before = copy.deepcopy(event)
    result = run("reduce", [s0, event, data])
    assert s0 == s0_before
    assert data == data_before
    assert event == event_before
    return result


@pytest.mark.parametrize(
    "event, expected_transform",
    [
        ({"type": "drag", "dx": 10, "dy": -5}, {"scale": 1, "tx": 50, "ty": 35}),
        ({"type": "wheel", "deltaY": -1, "x": 360, "y": 200}, {"scale": 1.1, "tx": 8, "ty": 24}),
        ({"type": "center", "id": "b"}, {"scale": 1, "tx": -120, "ty": 64}),
        ({"type": "center", "id": "zz"}, {"scale": 1, "tx": 40, "ty": 40}),
        ({"type": "fit", "ids": ["b", "zz"]}, {"scale": 2, "tx": -600, "ty": -72}),
        ({"type": "fit", "ids": ["zz"]}, {"scale": 1, "tx": 40, "ty": 40}),
        ({"type": "minimap", "x": 40, "y": 20}, {"scale": 1, "tx": 200, "ty": 120}),
    ],
)
def test_transform_events(setup, event, expected_transform):
    run, data, s0 = setup
    result = reduce_checked(run, s0, event, data)
    assert_close(field(result, "transform"), expected_transform)
    assert_close(s0, EXPECTED_S0)


def test_center_unknown_id_unchanged(setup):
    run, data, s0 = setup
    result = reduce_checked(run, s0, {"type": "center", "id": "zz"}, data)
    assert_close(result, EXPECTED_S0)


def test_wheel_clamped_at_max_scale(setup):
    run, data, s0 = setup
    state = copy.deepcopy(s0)
    state["transform"] = {"scale": 4, "tx": 40, "ty": 40}
    result = reduce_checked(run, state, {"type": "wheel", "deltaY": -1, "x": 5, "y": 5}, data)
    assert_close(field(result, "transform"), {"scale": 4, "tx": 40, "ty": 40})
    assert_close(s0, EXPECTED_S0)


def test_highlight_sorted_distinct(setup):
    run, data, s0 = setup
    result = reduce_checked(run, s0, {"type": "highlight", "ids": ["b", "a", "b"]}, data)
    assert field(result, "highlight") == ["a", "b"]
    assert_close(s0, EXPECTED_S0)


def test_visible_ids(setup):
    run, data, s0 = setup
    result = reduce_checked(run, s0, {"type": "visible", "ids": ["b"]}, data)
    assert field(result, "visible") == ["b"]
    assert_close(s0, EXPECTED_S0)


def test_visible_null(setup):
    run, data, s0 = setup
    shown = reduce_checked(run, s0, {"type": "visible", "ids": ["b"]}, data)
    result = reduce_checked(run, shown, {"type": "visible", "ids": None}, data)
    assert field(result, "visible") is None
    result0 = reduce_checked(run, s0, {"type": "visible", "ids": None}, data)
    assert field(result0, "visible") is None
    assert_close(s0, EXPECTED_S0)


def test_column_mode_all(setup):
    run, data, s0 = setup
    result = reduce_checked(run, s0, {"type": "columnMode", "mode": "all"}, data)
    assert field(result, "mode") == "all"
    assert_close(s0, EXPECTED_S0)


@pytest.mark.parametrize(
    "event",
    [
        {"type": "columnMode", "mode": "bogus"},
        {"type": "nope"},
    ],
)
def test_no_op_events_equal_s0(setup, event):
    run, data, s0 = setup
    result = reduce_checked(run, s0, event, data)
    assert_close(result, EXPECTED_S0)
    assert_close(result, s0)
    assert_close(s0, EXPECTED_S0)


def test_resize(setup):
    run, data, s0 = setup
    result = reduce_checked(run, s0, {"type": "resize", "w": 100, "h": 50}, data)
    assert_close(field(result, "viewport"), {"w": 100, "h": 50})
    assert_close(s0, EXPECTED_S0)