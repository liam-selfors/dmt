# hotdocs-criterion: sha256:7c0881b5e4ef877192ba3c7a8e61e9623cb421c40e67b5e5d0bf2f321c79cb1a
import copy

import pytest

import erd_viewer_interact


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _col(name, type_, nullable=False, pk=False, fk=False, unique=False):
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


def _node(id_, schema, columns, description=""):
    return {
        "id": id_,
        "name": id_,
        "schema": schema,
        "database": None,
        "package": "shop",
        "resource_type": "entity",
        "relation_key": schema + "." + id_,
        "subject_area": "sales",
        "tags": [],
        "owner": None,
        "description": description,
        "columns": columns,
        "change": None,
        "dbt": {"sources": [], "models": []},
    }


def _edge(source, target, name, columns, cardinality="many_to_one"):
    return {
        "id": source + "|" + name,
        "source": source,
        "target": target,
        "name": name,
        "columns": columns,
        "referenced_columns": ["id"],
        "cardinality": cardinality,
        "optional": False,
        "mode": None,
        "change": None,
    }


def _graph():
    nodes = [
        _node("audit", "ops", [_col("id", "bigint", pk=True)]),
        _node("customer", "core", [
            _col("id", "bigint", pk=True),
            _col("region_id", "bigint", fk=True),
        ], description="People who buy"),
        _node("line", "core", [
            _col("id", "bigint", pk=True),
            _col("order_id", "bigint", fk=True),
        ]),
        _node("orders", "core", [
            _col("id", "bigint", pk=True),
            _col("customer_id", "bigint", fk=True),
        ]),
        _node("region", "core", [
            _col("id", "bigint", pk=True),
            _col("name", "text", nullable=True),
        ]),
    ]
    edges = [
        _edge("customer", "region", "fk_customer_region", ["region_id"]),
        _edge("line", "orders", "fk_line_orders", ["order_id"]),
        _edge("orders", "customer", "fk_orders_customer", ["customer_id"]),
    ]
    edges.sort(key=lambda e: e["id"])
    return {
        "nodes": nodes,
        "edges": edges,
        "subject_areas": ["sales"],
        "schemas": ["core", "ops"],
        "packages": ["shop"],
    }


@pytest.fixture
def setup(asset_runner):
    run = asset_runner("static/explorer.js")
    graph = _graph()
    by_id = {n["id"]: n for n in graph["nodes"]}

    def detail(node_id):
        return run("detailHtml", [by_id[node_id], graph])

    init = run("initialState", [])
    loaded = run("reduce", [init, {"type": "load", "hash": "#focus=orders&hops=2"}, graph])
    state = field(loaded, "state")
    return run, graph, detail, state


def _reduce(run, state, event, graph):
    out = run("reduce", [copy.deepcopy(state), event, graph])
    return field(out, "state"), field(out, "effects")


def test_ac_vint_007(setup):
    run, G, D, S = setup

    assert S == {"focus": "orders", "hops": 2, "q": "", "path": [], "selected": "orders"}

    # shift-select builds a path
    st, eff = _reduce(run, S, {"type": "select", "id": "line", "shift": True}, G)
    assert eff == [
        {"type": "viewer", "event": {"type": "highlight", "ids": ["orders", "line"]}},
        {"type": "hash", "value": "#focus=orders&hops=2&path=orders,line"},
    ]
    assert st["path"] == ["orders", "line"]

    # shift-select of the already selected node
    st, eff = _reduce(run, S, {"type": "select", "id": "orders", "shift": True}, G)
    assert eff == [{"type": "detail", "html": D("orders")}]

    # plain select
    st, eff = _reduce(run, S, {"type": "select", "id": "region", "shift": False}, G)
    assert eff == [{"type": "detail", "html": D("region")}]
    assert st["selected"] == "region"
    assert st["path"] == []

    # unknown id ignored
    st, eff = _reduce(run, S, {"type": "select", "id": "zz", "shift": True}, G)
    assert eff == []
    assert st == S

    # Escape
    st, eff = _reduce(run, S, {"type": "key", "key": "Escape", "tag": "DIV"}, G)
    assert eff == [
        {"type": "viewer", "event": {"type": "highlight", "ids": []}},
        {"type": "searchText", "text": ""},
        {"type": "results", "html": ""},
        {"type": "hash", "value": "#"},
    ]
    assert st == {"focus": None, "hops": 2, "q": "", "path": [], "selected": None}

    # other keys
    _, eff = _reduce(run, S, {"type": "key", "key": "/", "tag": "DIV"}, G)
    assert eff == [{"type": "focusSearch"}]
    _, eff = _reduce(run, S, {"type": "key", "key": "f", "tag": "DIV"}, G)
    assert eff == [{"type": "viewer", "event": {"type": "fit"}}]
    _, eff = _reduce(run, S, {"type": "key", "key": "f", "tag": "INPUT"}, G)
    assert eff == []
    _, eff = _reduce(run, S, {"type": "key", "key": "x", "tag": "DIV"}, G)
    assert eff == []

    # filters
    _, eff = _reduce(run, S, {"type": "filters", "filters": {"schemas": ["core"]}}, G)
    assert eff == [{"type": "viewer", "event": {
        "type": "visible", "ids": ["customer", "line", "orders", "region"]}}]

    _, eff = _reduce(run, S, {"type": "filters", "filters": {
        "schemas": [], "tags": [], "subjectAreas": [], "packages": [],
        "changedOnly": False}}, G)
    assert eff == [{"type": "viewer", "event": {"type": "visible", "ids": None}}]

    # column mode
    _, eff = _reduce(run, S, {"type": "columnMode", "mode": "all"}, G)
    assert eff == [{"type": "viewer", "event": {"type": "columnMode", "mode": "all"}}]

    # unknown event
    st, eff = _reduce(run, S, {"type": "bogus"}, G)
    assert eff == []
    assert st == S