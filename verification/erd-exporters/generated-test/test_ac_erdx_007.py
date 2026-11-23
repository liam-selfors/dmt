# hotdocs-criterion: sha256:7881200380ae5bfc89cb9f3fdf22b7a5f67503121753ccc03d2eb20bdd7f6125
import erd_exporters


def column(name, type_, pk=False, fk=False, unique=False, nullable=None, description=""):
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


def node(name, columns, schema="core", description="", change=None, package="shop"):
    return {
        "id": "entity." + package + "." + name,
        "name": name,
        "schema": schema,
        "database": None,
        "package": package,
        "resource_type": "entity",
        "relation_key": schema + "." + name,
        "subject_area": "sales",
        "tags": [],
        "owner": None,
        "description": description,
        "columns": columns,
        "change": change,
        "dbt": {"sources": [], "models": []},
    }


def edge(source_name, target_name, fk_name, columns, referenced_columns,
         cardinality="many_to_one", optional=False, package="shop"):
    source_id = "entity." + package + "." + source_name
    target_id = "entity." + package + "." + target_name
    return {
        "id": source_id + "|" + fk_name,
        "source": source_id,
        "target": target_id,
        "name": fk_name,
        "columns": list(columns),
        "referenced_columns": list(referenced_columns),
        "cardinality": cardinality,
        "optional": optional,
        "mode": None,
        "change": None,
    }


def graph(nodes, edges):
    nodes = sorted(nodes, key=lambda n: n["id"])
    edges = sorted(edges, key=lambda e: e["id"])
    return {
        "nodes": nodes,
        "edges": edges,
        "subject_areas": ["sales"],
        "schemas": sorted({n["schema"] for n in nodes}),
        "packages": ["shop"],
    }


def base_nodes(customer_description=""):
    customer = node(
        "customer",
        [column("id", "bigint", pk=True)],
        description=customer_description,
    )
    orders = node(
        "orders",
        [
            column("id", "bigint", pk=True),
            column("customer_id", "bigint", fk=True, nullable=False),
        ],
    )
    return [customer, orders]


def base_edges():
    return [edge("orders", "customer", "fk_orders_customer", ["customer_id"], ["id"])]


def test_mermaid_omits_dropped_node_and_its_edges():
    legacy = node("legacy", [column("id", "bigint", pk=True)], change="dropped")
    legacy_edge = edge("orders", "legacy", "fk_orders_legacy", ["customer_id"], ["id"])
    g = graph(base_nodes() + [legacy], base_edges() + [legacy_edge])

    out = erd_exporters.export(g, "mermaid")

    assert isinstance(out, str)
    assert "legacy" not in out
    assert out.endswith("  customer ||--|{ orders : \"fk_orders_customer\"\n")


def test_dbml_composite_foreign_key():
    a = node(
        "a",
        [column("k1", "bigint", pk=True), column("k2", "bigint", pk=True)],
    )
    b = node(
        "b",
        [
            column("k1", "bigint", fk=True, nullable=False),
            column("k2", "bigint", fk=True, nullable=False),
        ],
    )
    e = edge("b", "a", "fk_b_a", ["k1", "k2"], ["k1", "k2"])
    g = graph([a, b], [e])

    out = erd_exporters.export(g, "dbml")

    assert "Ref fk_b_a: core.b.(k1, k2) > core.a.(k1, k2)" in out


def test_dot_described_node_label():
    g = graph(base_nodes(customer_description="People's data"), base_edges())

    out = erd_exporters.export(g, "dot")

    assert (
        "<tr><td><b>customer</b></td></tr>"
        "<tr><td><i>People's data</i></td></tr>"
        "<tr><td>id bigint</td></tr>"
    ) in out