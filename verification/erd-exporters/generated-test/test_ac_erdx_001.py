# hotdocs-criterion: sha256:cb618c2aec3b59034d1d751e2e492a4d97c194009a12c0721e27c88374b325d3
import copy

import pytest

import erd_exporters


def _column(name, type_, *, nullable=True, pk=False, fk=False, unique=False):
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


def _node(name, columns):
    return {
        "id": "entity.shop." + name,
        "name": name,
        "schema": "core",
        "database": None,
        "package": "shop",
        "resource_type": "entity",
        "relation_key": "core." + name,
        "subject_area": "sales",
        "tags": [],
        "owner": None,
        "description": "",
        "columns": columns,
        "change": None,
        "dbt": {"sources": [], "models": []},
    }


def _graph(cardinality="many_to_one", optional=False):
    customer = _node(
        "customer",
        [
            _column("id", "bigint", nullable=False, pk=True),
            _column("email", "string(320)", nullable=True, unique=True),
        ],
    )
    orders = _node(
        "orders",
        [
            _column("id", "bigint", nullable=False, pk=True),
            _column("customer_id", "bigint", nullable=False, fk=True),
            _column("amount", "decimal(10,2)", nullable=True),
        ],
    )
    edge = {
        "id": "entity.shop.orders|fk_orders_customer",
        "source": "entity.shop.orders",
        "target": "entity.shop.customer",
        "name": "fk_orders_customer",
        "columns": ["customer_id"],
        "referenced_columns": ["id"],
        "cardinality": cardinality,
        "optional": optional,
        "mode": None,
        "change": None,
    }
    return {
        "nodes": [customer, orders],
        "edges": [edge],
        "subject_areas": ["sales"],
        "schemas": ["core"],
        "packages": ["shop"],
    }


def test_mermaid_mandatory_many_to_one_exact_output():
    graph = _graph("many_to_one", False)
    out = erd_exporters.export(graph, "mermaid")
    expected = (
        "erDiagram\n"
        "  customer {\n"
        "    bigint id PK\n"
        "    string_320 email UK\n"
        "  }\n"
        "  orders {\n"
        "    bigint id PK\n"
        "    bigint customer_id FK\n"
        "    decimal_10_2 amount\n"
        "  }\n"
        "  customer ||--o{ orders : \"fk_orders_customer\"\n"
    )
    assert out == expected


@pytest.mark.parametrize(
    "cardinality, optional, expected_last",
    [
        ("many_to_one", True, "  customer |o--o{ orders : \"fk_orders_customer\""),
        ("one_to_one", True, "  customer |o--o| orders : \"fk_orders_customer\""),
        ("one_to_one", False, "  customer ||--o| orders : \"fk_orders_customer\""),
    ],
)
def test_mermaid_edge_variants_last_line(cardinality, optional, expected_last):
    graph = _graph(cardinality, optional)
    out = erd_exporters.export(copy.deepcopy(graph), "mermaid")
    lines = out.rstrip("\n").split("\n")
    assert lines[-1] == expected_last


def test_plantuml_optional_many_to_one_edge():
    graph = _graph("many_to_one", True)
    out = erd_exporters.export(graph, "plantuml")
    assert "customer |o..o{ orders" in out