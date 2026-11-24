# hotdocs-criterion: sha256:8d7ef2069bb9e6317dd7556279abdf6cdfee942e43c7c3836e1650201d8ef3d1
import erd_viewer_interact  # noqa: F401

import pytest


ASSET = "static/explorer.js"


def make_column(name, type_, nullable, pk=False, fk=False, unique=False, classification=None):
    return {
        "name": name,
        "type": type_,
        "nullable": nullable,
        "pk": pk,
        "fk": fk,
        "unique": unique,
        "description": "",
        "classification": classification,
    }


def make_node(node_id, name, schema="core", package="shop", description="", columns=None, models=None):
    return {
        "id": node_id,
        "name": name,
        "schema": schema,
        "database": None,
        "package": package,
        "resource_type": "entity",
        "relation_key": schema + "." + name,
        "subject_area": None,
        "tags": [],
        "owner": None,
        "description": description,
        "columns": columns if columns is not None else [],
        "change": None,
        "dbt": {"sources": [], "models": models if models is not None else []},
    }


def make_edge(source, target, name, columns, mode):
    return {
        "id": source + "|" + name,
        "source": source,
        "target": target,
        "name": name,
        "columns": columns,
        "referenced_columns": ["id"],
        "cardinality": "many_to_one",
        "optional": False,
        "mode": mode,
        "change": None,
    }


def make_graph(nodes, edges):
    nodes = sorted(nodes, key=lambda n: n["id"])
    edges = sorted(edges, key=lambda e: e["id"])
    return {
        "nodes": nodes,
        "edges": edges,
        "subject_areas": [],
        "schemas": sorted({n["schema"] for n in nodes}),
        "packages": sorted({n["package"] for n in nodes}),
    }


def orders_graph():
    orders = make_node(
        "entity.shop.orders",
        "orders",
        description="",
        columns=[
            make_column("id", "bigint", False, pk=True),
            make_column("customer_id", "bigint", False, fk=True),
            make_column("note", "text", True, classification="pii"),
        ],
        models=["stg_orders"],
    )
    customer = make_node(
        "entity.shop.customer",
        "customer",
        columns=[make_column("id", "bigint", False, pk=True)],
    )
    line = make_node(
        "entity.shop.line",
        "line",
        columns=[
            make_column("id", "bigint", False, pk=True),
            make_column("order_id", "bigint", False, fk=True),
        ],
    )
    edges = [
        make_edge("entity.shop.orders", "entity.shop.customer", "fk_orders_customer", ["customer_id"], "test"),
        make_edge("entity.shop.line", "entity.shop.orders", "fk_line_orders", ["order_id"], None),
    ]
    return orders, make_graph([orders, customer, line], edges)


def test_detail_html_full_node(asset_runner):
    run = asset_runner(ASSET)
    orders, graph = orders_graph()
    expected = (
        "<h2>orders</h2><p class=\"dmt-sub\">core · shop</p>"
        "<table class=\"dmt-cols\"><tr><th>column</th><th>type</th><th>nullable</th>"
        "<th>keys</th><th>classification</th></tr>"
        "<tr><td>id</td><td>bigint</td><td>no</td><td>PK</td><td></td></tr>"
        "<tr><td>customer_id</td><td>bigint</td><td>no</td><td>FK</td><td></td></tr>"
        "<tr><td>note</td><td>text</td><td>yes</td><td></td><td>pii</td></tr></table>"
        "<h3>References</h3><ul><li>fk_orders_customer → customer (test)</li></ul>"
        "<h3>Referenced by</h3><ul><li>fk_line_orders ← line (-)</li></ul>"
        "<h3>dbt</h3><ul><li>stg_orders</li></ul>"
    )
    assert run("detailHtml", [orders, graph]) == expected


def test_detail_html_escapes_and_omits_empty_sections(asset_runner):
    run = asset_runner(ASSET)
    node = make_node("entity.shop.script", "<script>", description="a & b", columns=[], models=[])
    graph = make_graph([node], [])
    result = run("detailHtml", [node, graph])
    assert isinstance(result, str)
    assert "<h2>&lt;script&gt;</h2>" in result
    assert "<p>a &amp; b</p>" in result
    assert "<script>" not in result
    assert "<h3>" not in result


def test_results_html(asset_runner):
    run = asset_runner(ASSET)
    c = make_node("c", "cust<")
    o = make_node("o", "orders")
    g = make_graph([c, o], [])
    hits = [
        {"id": "c", "score": 100, "match": "name", "column": None},
        {"id": "o", "score": 40, "match": "column", "column": "c_id"},
    ]
    expected = (
        "<li class=\"dmt-result\" data-id=\"c\">cust&lt;</li>"
        "<li class=\"dmt-result\" data-id=\"o\">orders <small>c_id</small></li>"
    )
    assert run("resultsHtml", [hits, g]) == expected