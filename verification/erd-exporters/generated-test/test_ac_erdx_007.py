# hotdocs-criterion: sha256:ee12133e777015aca7295c6c545e8b568f2e6c4be8ae329007c8df888b0cb049
import erd_exporters


def make_column(name, type_, *, pk=False, fk=False, unique=False, nullable=None, description=""):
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


def make_node(name, columns, *, schema="core", package="shop", description="", change=None):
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


def make_edge(source_id, target_id, name, columns, referenced_columns,
              *, cardinality="many_to_one", optional=False, change=None):
    return {
        "id": source_id + "|" + name,
        "source": source_id,
        "target": target_id,
        "name": name,
        "columns": list(columns),
        "referenced_columns": list(referenced_columns),
        "cardinality": cardinality,
        "optional": optional,
        "mode": None,
        "change": change,
    }


def make_graph(nodes, edges):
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


def base_nodes_and_edges(customer_description=""):
    customer = make_node(
        "customer",
        [make_column("id", "bigint", pk=True)],
        description=customer_description,
    )
    orders = make_node(
        "orders",
        [
            make_column("id", "bigint", pk=True),
            make_column("customer_id", "bigint", fk=True, nullable=False),
        ],
    )
    edge = make_edge(
        "entity.shop.orders",
        "entity.shop.customer",
        "fk_orders_customer",
        ["customer_id"],
        ["id"],
        cardinality="many_to_one",
        optional=False,
    )
    return [customer, orders], [edge]


def test_dropped_node_and_its_edges_omitted_from_mermaid():
    nodes, edges = base_nodes_and_edges()
    legacy = make_node(
        "legacy",
        [make_column("id", "bigint", pk=True)],
        change="dropped",
    )
    nodes.append(legacy)
    edges.append(
        make_edge(
            "entity.shop.orders",
            "entity.shop.legacy",
            "fk_orders_legacy",
            ["id"],
            ["id"],
        )
    )
    graph = make_graph(nodes, edges)
    # Sanity: the dropped edge sorts after the kept one in graph order.
    assert [e["id"] for e in graph["edges"]] == [
        "entity.shop.orders|fk_orders_customer",
        "entity.shop.orders|fk_orders_legacy",
    ]

    out = erd_exporters.export(graph, "mermaid")

    assert isinstance(out, str)
    assert "legacy" not in out
    assert out.endswith("  customer ||--|{ orders : \"fk_orders_customer\"\n")


def test_dbml_composite_key_ref():
    a = make_node(
        "a",
        [
            make_column("k1", "bigint", pk=True),
            make_column("k2", "bigint", pk=True),
        ],
    )
    b = make_node(
        "b",
        [
            make_column("k1", "bigint", fk=True, nullable=False),
            make_column("k2", "bigint", fk=True, nullable=False),
        ],
    )
    edge = make_edge(
        "entity.shop.b",
        "entity.shop.a",
        "fk_b_a",
        ["k1", "k2"],
        ["k1", "k2"],
    )
    graph = make_graph([a, b], [edge])

    out = erd_exporters.export(graph, "dbml")

    assert isinstance(out, str)
    assert "Ref fk_b_a: core.b.(k1, k2) > core.a.(k1, k2)" in out


def test_dot_described_node_label():
    nodes, edges = base_nodes_and_edges(customer_description="People's data")
    graph = make_graph(nodes, edges)

    out = erd_exporters.export(graph, "dot")

    assert isinstance(out, str)
    assert (
        "<tr><td><b>customer</b></td></tr>"
        "<tr><td><i>People's data</i></td></tr>"
        "<tr><td>id bigint</td></tr>"
    ) in out