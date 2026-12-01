# hotdocs-criterion: sha256:2724947abc666ea7b46640e489f12b4e238f343832e3bd5b2138ef1e7f6171a1
import erd_exporters


def col(name, type_, *, pk=False, fk=False, unique=False, nullable=None, description=""):
    if nullable is None:
        nullable = not pk
    return {
        "name": name,
        "type": type_,
        "nullable": nullable,
        "pk": pk,
        "fk": fk,
        "unique": unique,
        "description": description,
        "classification": None,
    }


def node(name, columns, *, schema="core", package="shop", description="", change=None):
    return {
        "id": "entity." + package + "." + name,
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
        "columns": columns,
        "change": change,
        "dbt": {"sources": [], "models": []},
    }


def edge(source, target, name, columns, referenced_columns, *, package="shop",
         cardinality="many_to_one", optional=False, change=None):
    source_id = "entity." + package + "." + source
    return {
        "id": source_id + "|" + name,
        "source": source_id,
        "target": "entity." + package + "." + target,
        "name": name,
        "columns": columns,
        "referenced_columns": referenced_columns,
        "cardinality": cardinality,
        "optional": optional,
        "mode": None,
        "change": change,
    }


def graph(nodes, edges):
    nodes = sorted(nodes, key=lambda n: n["id"])
    edges = sorted(edges, key=lambda e: e["id"])
    schemas = sorted({n["schema"] for n in nodes})
    packages = sorted({n["package"] for n in nodes})
    return {
        "nodes": nodes,
        "edges": edges,
        "subject_areas": [],
        "schemas": schemas,
        "packages": packages,
    }


def base_nodes():
    customer = node("customer", [col("id", "bigint", pk=True)])
    orders = node(
        "orders",
        [col("id", "bigint", pk=True), col("customer_id", "bigint", fk=True, nullable=False)],
    )
    return customer, orders


def test_dropped_node_and_its_edges_omitted_from_mermaid():
    customer, orders = base_nodes()
    legacy = node("legacy", [col("id", "bigint", pk=True)], change="dropped")
    g = graph(
        [customer, orders, legacy],
        [
            edge("orders", "customer", "fk_orders_customer", ["customer_id"], ["id"]),
            edge("orders", "legacy", "fk_orders_legacy", ["id"], ["id"]),
        ],
    )
    out = erd_exporters.export(g, "mermaid")
    assert isinstance(out, str)
    assert "legacy" not in out
    assert out.endswith('  customer ||--o{ orders : "fk_orders_customer"\n')


def test_dbml_composite_foreign_key():
    a = node("a", [col("k1", "bigint", pk=True), col("k2", "bigint", pk=True)])
    b = node(
        "b",
        [col("k1", "bigint", fk=True, nullable=False), col("k2", "bigint", fk=True, nullable=False)],
    )
    g = graph([a, b], [edge("b", "a", "fk_b_a", ["k1", "k2"], ["k1", "k2"])])
    out = erd_exporters.export(g, "dbml")
    assert "Ref fk_b_a: core.b.(k1, k2) > core.a.(k1, k2)" in out


def test_dot_described_node_label():
    customer = node("customer", [col("id", "bigint", pk=True)], description="People's data")
    orders = node(
        "orders",
        [col("id", "bigint", pk=True), col("customer_id", "bigint", fk=True, nullable=False)],
    )
    g = graph(
        [customer, orders],
        [edge("orders", "customer", "fk_orders_customer", ["customer_id"], ["id"])],
    )
    out = erd_exporters.export(g, "dot")
    assert (
        "<tr><td><b>customer</b></td></tr><tr><td><i>People's data</i></td></tr>"
        "<tr><td>id bigint</td></tr>"
    ) in out