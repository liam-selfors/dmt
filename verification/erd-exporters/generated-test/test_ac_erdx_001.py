# hotdocs-criterion: sha256:5f01e5b4861e05f48364f9fcc7d4913569169afca77fedaae1f0cca203ad222a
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


def _node(node_id, name, columns):
    return {
        "id": node_id,
        "name": name,
        "schema": "core",
        "database": None,
        "package": "shop",
        "resource_type": "entity",
        "relation_key": "core." + name,
        "subject_area": None,
        "tags": [],
        "owner": None,
        "description": "",
        "columns": columns,
        "change": None,
        "dbt": {"sources": [], "models": []},
    }


def _graph():
    customer = _node(
        "entity.shop.customer",
        "customer",
        [
            _column("id", "bigint", nullable=False, pk=True),
            _column("email", "string(320)", nullable=True, unique=True),
        ],
    )
    orders = _node(
        "entity.shop.orders",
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
        "subject_areas": [],
        "schemas": ["core"],
        "packages": ["shop"],
    }


def test_ac_erdx_001_mermaid_export():
    output = erd_exporters.export(_graph(), "mermaid")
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
        "  customer ||--|{ orders : \"fk_orders_customer\"\n"
    )
    assert output == expected