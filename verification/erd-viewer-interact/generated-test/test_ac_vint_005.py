# hotdocs-criterion: sha256:3d390bbb35b637dab914a6200a80b13da8b66926624d6e67a9d0069a227070ab
import erd_viewer_interact  # noqa: F401

ASSET = "static/explorer.js"


def make_node(node_id, name, schema="core", package="shop", description="",
              columns=None, models=None):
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
        "columns": columns or [],
        "change": None,
        "dbt": {"sources": [], "models": models or []},
    }


def make_column(name, type_, nullable, pk=False, fk=False, unique=False,
                classification=None):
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


def make_edge(source, target, name, mode):
    return {
        "id": source + "|" + name,
        "source": source,
        "target": target,
        "name": name,
        "columns": ["x"],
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


def orders_fixture():
    orders = make_node(
        "entity.shop.orders",
        "orders",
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
        columns=[make_column("order_id", "bigint", False, fk=True)],
    )
    edges = [
        make_edge("entity.shop.orders", "entity.shop.customer",
                  "fk_orders_customer", "test"),
        make_edge("entity.shop.line", "entity.shop.orders",
                  "fk_line_orders", None),
    ]
    return orders, make_graph([orders, customer, line], edges)


def test_detail_html_exact(asset_runner):
    run = asset_runner(ASSET)
    orders, graph = orders_fixture()
    result = run("detailHtml", [orders, graph])
    expected = (
        "<h2>orders</h2><p class=\"dmt-sub\">core \u00b7 shop</p>"
        "<table class=\"dmt-cols\"><tr><th>column</th><th>type</th>"
        "<th>nullable</th><th>keys</th><th>classification</th></tr>"
        "<tr><td>id</td><td>bigint</td><td>no</td><td>PK</td><td></td></tr>"
        "<tr><td>customer_id</td><td>bigint</td><td>no</td><td>FK</td><td></td></tr>"
        "<tr><td>note</td><td>text</td><td>yes</td><td></td><td>pii</td></tr>"
        "</table>"
        "<h3>References</h3><ul><li>fk_orders_customer \u2192 customer (test)</li></ul>"
        "<h3>Referenced by</h3><ul><li>fk_line_orders \u2190 line (-)</li></ul>"
        "<h3>dbt</h3><ul><li>stg_orders</li></ul>"
    )
    assert result == expected


def test_detail_html_escapes_and_omits_empty_sections(asset_runner):
    run = asset_runner(ASSET)
    node = make_node("entity.shop.x", "<script>", description="a & b")
    graph = make_graph([node], [])
    result = run("detailHtml", [node, graph])
    assert isinstance(result, str)
    assert "<h2>&lt;script&gt;</h2>" in result
    assert "<p>a &amp; b</p>" in result
    assert "<script>" not in result
    assert "<h3>" not in result


def test_results_html_exact(asset_runner):
    run = asset_runner(ASSET)
    c = make_node("c", "cust<")
    o = make_node("o", "orders")
    graph = make_graph([c, o], [])
    hits = [
        {"id": "c", "score": 100, "match": "name", "column": None},
        {"id": "o", "score": 40, "match": "column", "column": "c_id"},
    ]
    result = run("resultsHtml", [hits, graph])
    assert result == (
        "<li class=\"dmt-result\" data-id=\"c\">cust&lt;</li>"
        "<li class=\"dmt-result\" data-id=\"o\">orders <small>c_id</small></li>"
    )