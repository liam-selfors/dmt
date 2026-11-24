# hotdocs-criterion: sha256:1b3472b76d3f90a0a1895bba9f34a2254961361fed3fa51edf474d539b6a5809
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


def make_edge(source, target, name, columns, referenced_columns, *,
              cardinality="many_to_one", optional=False, package="shop"):
    source_id = "entity." + package + "." + source
    target_id = "entity." + package + "." + target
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
        "change": None,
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


def base_nodes(customer_description=""):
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
    return customer, orders


def base_edge():
    return make_edge("orders", "customer", "fk_orders_customer", ["customer_id"], ["id"],
                     cardinality="many_to_one", optional=False)


def test_mermaid_omits_dropped_node_and_its_edges():
    customer, orders = base_nodes()
    legacy = make_node(
        "legacy",
        [make_column("id", "bigint", pk=True)],
        change="dropped",
    )
    legacy_edge = make_edge("orders", "legacy", "fk_orders_legacy", ["id"], ["id"])
    graph = make_graph([customer, orders, legacy], [base_edge(), legacy_edge])

    out = erd_exporters.export(graph, "mermaid")

    assert isinstance(out, str)
    assert "legacy" not in out
    assert out.endswith("  customer ||--|{ orders : \"fk_orders_customer\"\n")


def test_dbml_composite_foreign_key_ref():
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
    edge = make_edge("b", "a", "fk_b_a", ["k1", "k2"], ["k1", "k2"])
    graph = make_graph([a, b], [edge])

    out = erd_exporters.export(graph, "dbml")

    assert "Ref fk_b_a: core.b.(k1, k2) > core.a.(k1, k2)" in out


def test_dot_described_node_label():
    customer, orders = base_nodes(customer_description="People's data")
    graph = make_graph([customer, orders], [base_edge()])

    out = erd_exporters.export(graph, "dot")

    assert (
        "<tr><td><b>customer</b></td></tr><tr><td><i>People's data</i></td></tr>"
        "<tr><td>id bigint</td></tr>"
    ) in out