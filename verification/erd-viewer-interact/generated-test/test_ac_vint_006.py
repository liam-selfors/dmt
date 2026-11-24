# hotdocs-criterion: sha256:4142b1d1514652d0f23280c588e53ed94af756d131f8490917e6b316e69500d8
import copy

import erd_viewer_interact


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _column(name, pk=False, fk=False):
    return {
        "name": name,
        "type": "bigint",
        "nullable": not pk,
        "pk": pk,
        "fk": fk,
        "unique": False,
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


def _edge(source, target, name, column):
    return {
        "id": source + "|" + name,
        "source": source,
        "target": target,
        "name": name,
        "columns": [column],
        "referenced_columns": ["id"],
        "cardinality": "many_to_one",
        "optional": False,
        "mode": None,
        "change": None,
    }


def _graph():
    nodes = [
        _node("customer", [_column("id", pk=True), _column("region_id", fk=True)], "people who buy"),
        _node("line", [_column("id", pk=True), _column("order_id", fk=True)]),
        _node("orders", [_column("id", pk=True), _column("customer_id", fk=True)]),
        _node("region", [_column("id", pk=True), _column("label")], "sales regions"),
    ]
    edges = [
        _edge("customer", "region", "fk_customer_region", "region_id"),
        _edge("line", "orders", "fk_line_orders", "order_id"),
        _edge("orders", "customer", "fk_orders_customer", "customer_id"),
    ]
    return {
        "nodes": nodes,
        "edges": edges,
        "subject_areas": ["sales"],
        "schemas": ["core"],
        "packages": ["shop"],
    }


INITIAL = {"focus": None, "hops": 1, "q": "", "path": [], "selected": None}


def test_ac_vint_006_reduce_load_choose_search(asset_runner):
    run = asset_runner("static/explorer.js")
    G = _graph()
    G_copy = copy.deepcopy(G)
    nodes = {n["id"]: n for n in G["nodes"]}

    I = run("initialState", [])
    assert I == INITIAL
    I_copy = copy.deepcopy(I)

    def D(n):
        return run("detailHtml", [nodes[n], G])

    def R(t):
        return run("resultsHtml", [run("search", [G, t]), G])

    # load with focus, hops, q
    out = run("reduce", [I, {"type": "load", "hash": "#focus=orders&hops=2&q=cust"}, G])
    assert field(out, "state") == {
        "focus": "orders",
        "hops": 2,
        "q": "cust",
        "path": [],
        "selected": "orders",
    }
    ids2 = ["customer", "line", "orders", "region"]
    assert field(out, "effects") == [
        {"type": "searchText", "text": "cust"},
        {"type": "results", "html": R("cust")},
        {"type": "viewer", "event": {"type": "highlight", "ids": ids2}},
        {"type": "viewer", "event": {"type": "fit", "ids": ids2}},
        {"type": "detail", "html": D("orders")},
    ]
    assert I == I_copy

    # load with unknown focus, and empty hash
    for h in ["#focus=zz", ""]:
        out = run("reduce", [I, {"type": "load", "hash": h}, G])
        assert field(out, "state") == I_copy
        assert field(out, "effects") == []
        assert I == I_copy

    # choose
    out = run("reduce", [I, {"type": "choose", "id": "customer"}, G])
    assert field(out, "state") == {
        "focus": "customer",
        "hops": 1,
        "q": "",
        "path": [],
        "selected": "customer",
    }
    ids1 = ["customer", "orders", "region"]
    assert field(out, "effects") == [
        {"type": "viewer", "event": {"type": "highlight", "ids": ids1}},
        {"type": "viewer", "event": {"type": "fit", "ids": ids1}},
        {"type": "detail", "html": D("customer")},
        {"type": "hash", "value": "#focus=customer&hops=1"},
    ]
    assert I == I_copy

    # search
    out = run("reduce", [I, {"type": "search", "text": "re"}, G])
    assert field(field(out, "state"), "q") == "re"
    assert field(out, "effects") == [
        {"type": "results", "html": R("re")},
        {"type": "hash", "value": "#q=re"},
    ]
    assert I == I_copy
    assert I == INITIAL
    assert G == G_copy