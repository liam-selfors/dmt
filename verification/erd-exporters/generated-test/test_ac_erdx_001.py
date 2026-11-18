# hotdocs-criterion: sha256:d3d71479d05b7be27f2735b433a1e4aea3ff606e2c507a9b9473e1bce3be633e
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


def _graph():
    customer = _node(
        "customer",
        [
            _column("id", "bigint", nullable=False, pk=True),
            _column("email", "string(320)", unique=True),
        ],
    )
    orders = _node(
        "orders",
        [
            _column("id", "bigint", nullable=False, pk=True),
            _column("customer_id", "bigint", nullable=False, fk=True),
            _column("amount", "decimal(10,2)"),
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


def test_ac_erdx_001_mermaid_export():
    graph = _graph()
    output = erd_exporters.export(graph, "mermaid")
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