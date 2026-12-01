# hotdocs-criterion: sha256:323cdfc71506018aba8cc9550efb1be9c1a4a7037ed892e3f2fb535b3775a13f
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


def _node(name, columns, description=""):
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
        "description": description,
        "columns": columns,
        "change": None,
        "dbt": {"sources": [], "models": []},
    }


def _graph():
    customer = _node(
        "customer",
        [
            _column("id", "bigint", nullable=False, pk=True),
            _column("name", "varchar(100)", nullable=True),
        ],
        description="People's data",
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
        "cardinality": "many_to_one",
        "optional": False,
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


def test_ac_erdx_002_text_formats():
    graph = _graph()

    dbml = erd_exporters.export(graph, "dbml")
    dbml_lines = dbml.splitlines()
    assert "Table core.customer {" in dbml_lines
    assert '  id "bigint" [pk, not null]' in dbml_lines
    assert "Ref fk_orders_customer: core.orders.customer_id > core.customer.id" in dbml_lines

    plantuml = erd_exporters.export(graph, "plantuml")
    assert plantuml.startswith("@startuml")
    assert "customer ||..o{ orders" in plantuml

    dot = erd_exporters.export(graph, "dot")
    assert dot.startswith("digraph erd {")
    assert '-> "entity.shop.customer"' in dot

    mermaid_keys = erd_exporters.export(graph, "mermaid", column_mode="keys")
    assert mermaid_keys.startswith("erDiagram")
    assert not any("amount" in line for line in mermaid_keys.splitlines())
    # key columns are still shown in keys mode
    assert any(line.strip() == "bigint customer_id FK" for line in mermaid_keys.splitlines())