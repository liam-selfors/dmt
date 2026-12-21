# hotdocs-criterion: sha256:54b3ad0d1cdfd154a61f22598094babbf71c445c96889ecf6971ea843fffa80d
"""AC-VINT-007: reduce over select, key, filters, columnMode and unknown events.

Covers R-VINT-003.
"""
import copy

import pytest

import erd_viewer_interact  # noqa: F401  (component under test)


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _col(name, type_, pk=False, fk=False, unique=False, nullable=False):
    return {
        "name": name,
        "type": type_,
        "nullable": nullable,
        "pk": pk,
        "fk": fk,
        "unique": unique,
        "description": "",
        "classification": None,
    }


def _node(id_, schema, columns, subject_area="sales"):
    return {
        "id": id_,
        "name": id_,
        "schema": schema,
        "database": None,
        "package": "shop",
        "resource_type": "entity",
        "relation_key": schema + "." + id_,
        "subject_area": subject_area,
        "tags": [],
        "owner": None,
        "description": "",
        "columns": columns,
        "change": None,
        "dbt": {"sources": [], "models": []},
    }


def _edge(source, target, name, columns, referenced_columns):
    return {
        "id": source + "|" + name,
        "source": source,
        "target": target,
        "name": name,
        "columns": columns,
        "referenced_columns": referenced_columns,
        "cardinality": "many_to_one",
        "optional": False,
        "mode": None,
        "change": None,
    }


def _graph():
    nodes = [
        _node("customer", "core", [
            _col("id", "bigint", pk=True),
            _col("region_id", "bigint", fk=True),
        ]),
        _node("line", "core", [
            _col("id", "bigint", pk=True),
            _col("order_id", "bigint", fk=True),
            _col("product_id", "bigint", fk=True),
        ]),
        _node("orders", "core", [
            _col("id", "bigint", pk=True),
            _col("customer_id", "bigint", fk=True),
        ]),
        _node("product", "catalog", [
            _col("id", "bigint", pk=True),
        ], subject_area="catalog"),
        _node("region", "core", [
            _col("id", "bigint", pk=True),
            _col("name", "varchar", unique=True),
        ]),
    ]
    edges = [
        _edge("customer", "region", "fk_customer_region", ["region_id"], ["id"]),
        _edge("line", "orders", "fk_line_orders", ["order_id"], ["id"]),
        _edge("line", "product", "fk_line_product", ["product_id"], ["id"]),
        _edge("orders", "customer", "fk_orders_customer", ["customer_id"], ["id"]),
    ]
    edges.sort(key=lambda e: e["id"])
    return {
        "nodes": nodes,
        "edges": edges,
        "subject_areas": ["catalog", "sales"],
        "schemas": ["catalog", "core"],
        "packages": ["shop"],
    }


@pytest.fixture
def run(asset_runner):
    return asset_runner("static/explorer.js")


@pytest.fixture
def graph():
    return _graph()


@pytest.fixture
def S(run, graph):
    init = run("initialState", [])
    out = run("reduce", [init, {"type": "load", "hash": "#focus=orders&hops=2"}, graph])
    return field(out, "state")


def D(run, graph, node_id):
    node = next(n for n in graph["nodes"] if n["id"] == node_id)
    return run("detailHtml", [node, graph])


def _reduce(run, S, event, graph):
    before_s = copy.deepcopy(S)
    before_g = copy.deepcopy(graph)
    out = run("reduce", [S, event, graph])
    assert S == before_s
    assert graph == before_g
    return field(out, "state"), field(out, "effects")


def test_shift_select_builds_path(run, graph, S):
    state, effects = _reduce(run, S, {"type": "select", "id": "line", "shift": True}, graph)
    assert effects == [
        {"type": "viewer", "event": {"type": "highlight", "ids": ["orders", "line"]}},
        {"type": "hash", "value": "#focus=orders&hops=2&path=orders,line"},
    ]
    assert field(state, "path") == ["orders", "line"]


def test_shift_select_same_as_selected_shows_detail(run, graph, S):
    state, effects = _reduce(run, S, {"type": "select", "id": "orders", "shift": True}, graph)
    assert effects == [{"type": "detail", "html": D(run, graph, "orders")}]


def test_plain_select_sets_selected(run, graph, S):
    state, effects = _reduce(run, S, {"type": "select", "id": "region", "shift": False}, graph)
    assert effects == [{"type": "detail", "html": D(run, graph, "region")}]
    assert field(state, "selected") == "region"
    assert field(state, "path") == []


def test_select_unknown_id_ignored(run, graph, S):
    state, effects = _reduce(run, S, {"type": "select", "id": "zz", "shift": True}, graph)
    assert effects == []
    assert state == S


def test_escape_clears(run, graph, S):
    state, effects = _reduce(run, S, {"type": "key", "key": "Escape", "tag": "DIV"}, graph)
    assert effects == [
        {"type": "viewer", "event": {"type": "highlight", "ids": []}},
        {"type": "searchText", "text": ""},
        {"type": "results", "html": ""},
        {"type": "hash", "value": "#"},
    ]
    assert state == {"focus": None, "hops": 2, "q": "", "path": [], "selected": None}


@pytest.mark.parametrize(
    "event, expected",
    [
        ({"type": "key", "key": "/", "tag": "DIV"}, [{"type": "focusSearch"}]),
        ({"type": "key", "key": "f", "tag": "DIV"}, [{"type": "viewer", "event": {"type": "fit"}}]),
        ({"type": "key", "key": "f", "tag": "INPUT"}, []),
        ({"type": "key", "key": "x", "tag": "DIV"}, []),
    ],
)
def test_other_keys(run, graph, S, event, expected):
    _state, effects = _reduce(run, S, event, graph)
    assert effects == expected


def test_filters_schema(run, graph, S):
    _state, effects = _reduce(run, S, {"type": "filters", "filters": {"schemas": ["core"]}}, graph)
    assert effects == [
        {"type": "viewer", "event": {"type": "visible", "ids": ["customer", "line", "orders", "region"]}}
    ]


def test_filters_empty(run, graph, S):
    event = {
        "type": "filters",
        "filters": {"schemas": [], "tags": [], "subjectAreas": [], "packages": [], "changedOnly": False},
    }
    _state, effects = _reduce(run, S, event, graph)
    assert effects == [{"type": "viewer", "event": {"type": "visible", "ids": None}}]


def test_column_mode(run, graph, S):
    _state, effects = _reduce(run, S, {"type": "columnMode", "mode": "all"}, graph)
    assert effects == [{"type": "viewer", "event": {"type": "columnMode", "mode": "all"}}]


def test_bogus_event(run, graph, S):
    state, effects = _reduce(run, S, {"type": "bogus"}, graph)
    assert effects == []
    assert state == S