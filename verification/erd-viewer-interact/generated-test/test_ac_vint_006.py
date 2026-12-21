# hotdocs-criterion: sha256:568a5a7262ae5bcd406e75168a634dceab7054536402160411bdc9d221f3f509
"""AC-VINT-006: initialState and reduce return exactly the documented states
and effects, in order, without changing their arguments (R-VINT-003)."""

import copy

import pytest

import erd_viewer_interact  # noqa: F401  (component under test)


ASSET = "static/explorer.js"


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _column(name, type_, nullable, pk=False, fk=False, unique=False):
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


def _node(name, columns, description=""):
    return {
        "id": name,
        "name": name,
        "schema": "core",
        "database": None,
        "package": "shop",
        "resource_type": "entity",
        "relation_key": "core." + name,
        "subject_area": "sales",
        "tags": [],
        "owner": None,
        "description": description,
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


def make_graph():
    # Names equal ids. Undirected adjacency:
    #   line - orders - customer - region
    nodes = [
        _node(
            "customer",
            [
                _column("id", "bigint", False, pk=True),
                _column("region_id", "bigint", True, fk=True),
                _column("email", "varchar", True, unique=True),
            ],
            description="People who buy things",
        ),
        _node(
            "line",
            [
                _column("id", "bigint", False, pk=True),
                _column("orders_id", "bigint", False, fk=True),
                _column("qty", "integer", False),
            ],
        ),
        _node(
            "orders",
            [
                _column("id", "bigint", False, pk=True),
                _column("customer_id", "bigint", False, fk=True),
            ],
            description="Customer orders",
        ),
        _node(
            "region",
            [
                _column("id", "bigint", False, pk=True),
                _column("label", "varchar", True),
            ],
        ),
    ]
    edges = [
        _edge("customer", "region", "fk_customer_region", ["region_id"], ["id"]),
        _edge("line", "orders", "fk_line_orders", ["orders_id"], ["id"]),
        _edge("orders", "customer", "fk_orders_customer", ["customer_id"], ["id"]),
    ]
    return {
        "nodes": nodes,
        "edges": edges,
        "subject_areas": ["sales"],
        "schemas": ["core"],
        "packages": ["shop"],
    }


def _node_by_id(graph, node_id):
    return next(n for n in graph["nodes"] if n["id"] == node_id)


@pytest.fixture
def run(asset_runner):
    return asset_runner(ASSET)


@pytest.fixture
def graph():
    return make_graph()


def _D(run, graph, node_id):
    return run("detailHtml", [_node_by_id(graph, node_id), graph])


def _R(run, graph, text):
    hits = run("search", [graph, text])
    return run("resultsHtml", [hits, graph])


def test_initial_state(run):
    I = run("initialState", [])
    assert I == {"focus": None, "hops": 1, "q": "", "path": [], "selected": None}


def test_load_with_focus_hops_and_query(run, graph):
    I = run("initialState", [])
    I_before = copy.deepcopy(I)
    G_before = copy.deepcopy(graph)

    result = run(
        "reduce",
        [I, {"type": "load", "hash": "#focus=orders&hops=2&q=cust"}, graph],
    )

    ids = ["customer", "line", "orders", "region"]
    assert field(result, "state") == {
        "focus": "orders",
        "hops": 2,
        "q": "cust",
        "path": [],
        "selected": "orders",
    }
    assert field(result, "effects") == [
        {"type": "searchText", "text": "cust"},
        {"type": "results", "html": _R(run, graph, "cust")},
        {"type": "viewer", "event": {"type": "highlight", "ids": ids}},
        {"type": "viewer", "event": {"type": "fit", "ids": ids}},
        {"type": "detail", "html": _D(run, graph, "orders")},
    ]

    assert I == I_before
    assert I == run("initialState", [])
    assert graph == G_before


def test_load_unknown_focus_and_empty_hash(run, graph):
    I = run("initialState", [])
    I_before = copy.deepcopy(I)
    G_before = copy.deepcopy(graph)

    unknown = run("reduce", [I, {"type": "load", "hash": "#focus=zz"}, graph])
    empty = run("reduce", [I, {"type": "load", "hash": ""}, graph])

    assert field(unknown, "state") == I_before
    assert field(unknown, "effects") == []
    assert field(empty, "state") == I_before
    assert field(empty, "effects") == []

    assert I == I_before
    assert I == run("initialState", [])
    assert graph == G_before


def test_choose(run, graph):
    I = run("initialState", [])
    I_before = copy.deepcopy(I)
    G_before = copy.deepcopy(graph)

    result = run("reduce", [I, {"type": "choose", "id": "customer"}, graph])

    ids = ["customer", "orders", "region"]
    assert field(result, "state") == {
        "focus": "customer",
        "hops": 1,
        "q": "",
        "path": [],
        "selected": "customer",
    }
    assert field(result, "effects") == [
        {"type": "viewer", "event": {"type": "highlight", "ids": ids}},
        {"type": "viewer", "event": {"type": "fit", "ids": ids}},
        {"type": "detail", "html": _D(run, graph, "customer")},
        {"type": "hash", "value": "#focus=customer&hops=1"},
    ]

    assert I == I_before
    assert I == run("initialState", [])
    assert graph == G_before


def test_search(run, graph):
    I = run("initialState", [])
    I_before = copy.deepcopy(I)
    G_before = copy.deepcopy(graph)

    result = run("reduce", [I, {"type": "search", "text": "re"}, graph])

    assert field(field(result, "state"), "q") == "re"
    assert field(result, "effects") == [
        {"type": "results", "html": _R(run, graph, "re")},
        {"type": "hash", "value": "#q=re"},
    ]

    assert I == I_before
    assert I == run("initialState", [])
    assert graph == G_before