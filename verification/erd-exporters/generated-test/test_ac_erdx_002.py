# hotdocs-criterion: sha256:69cd1fd67bf12779813792beee70d8beb59c2fcdb38347602c47a8ad72d74439
import erd_exporters


def _column(name, type_, nullable, pk=False, fk=False, unique=False, description=""):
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


def _node(name, description, columns):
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
        "People's data",
        [
            _column("id", "bigint", False, pk=True),
            _column("name", "varchar", True),
        ],
    )
    orders = _node(
        "orders",
        "",
        [
            _column("id", "bigint", False, pk=True),
            _column("customer_id", "bigint", False, fk=True),
            _column("amount", "decimal(10,2)", True),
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


def test_ac_erdx_002_formats():
    graph = _graph()

    dbml = erd_exporters.export(graph, "dbml")
    assert "Table core.customer {" in dbml
    assert '  id "bigint" [pk, not null]' in dbml
    assert (
        "Ref fk_orders_customer: core.orders.customer_id > core.customer.id"
        in dbml
    )

    plantuml = erd_exporters.export(graph, "plantuml")
    assert plantuml.startswith("@startuml")
    assert "customer ||..|{ orders" in plantuml

    dot = erd_exporters.export(graph, "dot")
    assert dot.startswith("digraph erd {")
    assert '-> "entity.shop.customer"' in dot

    mermaid = erd_exporters.export(graph, "mermaid", column_mode="keys")
    assert mermaid.startswith("erDiagram")
    for line in mermaid.splitlines():
        assert "amount" not in line.split(), line
    assert "amount" not in mermaid