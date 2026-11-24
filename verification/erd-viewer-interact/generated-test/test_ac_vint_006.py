# hotdocs-criterion: sha256:b439cffe0bf4a9cc44479f05e8e66b1a098aec3c737b2a809009c72163bf1b13
import copy

import pytest

import erd_viewer_interact


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _col(name, ctype, pk=False, fk=False, unique=False, nullable=False):
    return {
        "name": name,
        "type": ctype,
        "nullable": nullable,
        "pk": pk,
        "fk": fk,
        "unique": unique,
        "description": "",
        "classification": None,
    }


def _node(name, columns, description="", subject_area="sales"):
    return {
        "id": name,
        "name": name,
        "schema": "core",
        "database": None,
        "package": "shop",
        "resource_type": "entity",
        "relation_key": "core." + name,
        "subject_area": subject_area,
        "tags": [],
        "owner": None,
        "description": description,
        "columns": columns,
        "change": None,
        "dbt": {"sources": [], "models": []},
    }


def _edge(source, target, name, columns):
    return {
        "id": source + "|" + name,
        "source": source,
        "target": target,
        "name": name,
        "columns": columns,
        "referenced_columns": ["id"],
        "cardinality": "many_to_one",
        "optional": False,
        "mode": None,
        "change": None,
    }


def _graph():
    nodes = [
        _node("audit", [_col("id", "bigint", pk=True)], subject_area="ops"),
        _node(
            "customer",
            [
                _col("id", "bigint", pk=True),
                _col("region_id", "bigint", fk=True),
                _col("email", "varchar", unique=True, nullable=True),
            ],
            description="People who buy",
        ),
        _node(
            "line",
            [
                _col("id", "bigint", pk=True),
                _col("orders_id", "bigint", fk=True),
                _col("qty", "integer"),
            ],
        ),
        _node(
            "orders",
            [
                _col("id", "bigint", pk=True),
                _col("customer_id", "bigint", fk=True),
                _col("placed_at", "timestamp", nullable=True),
            ],
        ),
        _node(
            "region",
            [_col("id", "bigint", pk=True), _col("label", "varchar")],
            subject_area="geo",
        ),
    ]
    edges = [
        _edge("customer", "region", "fk_customer_region", ["region_id"]),
        _edge("line", "orders", "fk_line_orders", ["orders_id"]),
        _edge("orders", "customer", "fk_orders_customer", ["customer_id"]),
    ]
    return {
        "nodes": nodes,
        "edges": edges,
        "subject_areas": ["geo", "ops", "sales"],
        "schemas": ["core"],
        "packages": ["shop"],
    }


EXPECTED_INITIAL = {"focus": None, "hops": 1, "q": "", "path": [], "selected": None}


@pytest.fixture
def run(asset_runner):
    return asset_runner("static/explorer.js")


def test_ac_vint_006(run):
    G = _graph()
    G_snapshot = copy.deepcopy(G)
    nodes_by_id = {n["id"]: n for n in G["nodes"]}

    I = run("initialState", [])
    assert I == EXPECTED_INITIAL
    I_snapshot = copy.deepcopy(I)

    def D(n):
        return run("detailHtml", [nodes_by_id[n], G])

    def R(t):
        return run("resultsHtml", [run("search", [G, t]), G])

    # load with focus, hops and q
    out = run("reduce", [I, {"type": "load", "hash": "#focus=orders&hops=2&q=cust"}, G])
    assert I == I_snapshot
    n2 = ["customer", "line", "orders", "region"]
    assert field(out, "state") == {
        "focus": "orders",
        "hops": 2,
        "q": "cust",
        "path": [],
        "selected": "orders",
    }
    assert field(out, "effects") == [
        {"type": "searchText", "text": "cust"},
        {"type": "results", "html": R("cust")},
        {"type": "viewer", "event": {"type": "highlight", "ids": n2}},
        {"type": "viewer", "event": {"type": "fit", "ids": n2}},
        {"type": "detail", "html": D("orders")},
    ]

    # load with unknown focus, and with an empty hash
    out_zz = run("reduce", [I, {"type": "load", "hash": "#focus=zz"}, G])
    assert I == I_snapshot
    out_empty = run("reduce", [I, {"type": "load", "hash": ""}, G])
    assert I == I_snapshot
    assert field(out_zz, "state") == EXPECTED_INITIAL
    assert field(out_empty, "state") == EXPECTED_INITIAL
    assert field(out_zz, "effects") == []
    assert field(out_empty, "effects") == []

    # choose
    out = run("reduce", [I, {"type": "choose", "id": "customer"}, G])
    assert I == I_snapshot
    n1 = ["customer", "orders", "region"]
    assert field(out, "state") == {
        "focus": "customer",
        "hops": 1,
        "q": "",
        "path": [],
        "selected": "customer",
    }
    assert field(out, "effects") == [
        {"type": "viewer", "event": {"type": "highlight", "ids": n1}},
        {"type": "viewer", "event": {"type": "fit", "ids": n1}},
        {"type": "detail", "html": D("customer")},
        {"type": "hash", "value": "#focus=customer&hops=1"},
    ]

    # search
    out = run("reduce", [I, {"type": "search", "text": "re"}, G])
    assert I == I_snapshot
    assert field(field(out, "state"), "q") == "re"
    assert field(out, "effects") == [
        {"type": "results", "html": R("re")},
        {"type": "hash", "value": "#q=re"},
    ]

    assert I == EXPECTED_INITIAL
    assert G == G_snapshot