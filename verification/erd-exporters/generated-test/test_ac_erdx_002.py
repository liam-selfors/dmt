# hotdocs-criterion: sha256:339562f4bf65f69275eed6ab0b7bee94f9dac51a47badfd374a761fcd9afdd47
"""AC-ERDX-002: export produces dbml, plantuml, dot and keys-mode mermaid as Formats.md states."""

import erd_exporters


def _column(name, type_, *, nullable, pk=False, fk=False, unique=False):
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
        [_column("id", "bigint", nullable=False, pk=True)],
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


def test_dbml_format():
    out = erd_exporters.export(_graph(), "dbml")
    assert isinstance(out, str)
    assert "Table core.customer {" in out
    assert '  id "bigint" [pk, not null]' in out
    assert (
        "Ref fk_orders_customer: core.orders.customer_id > core.customer.id" in out
    )


def test_plantuml_format():
    out = erd_exporters.export(_graph(), "plantuml")
    assert out.startswith("@startuml")
    assert "customer ||..o{ orders" in out


def test_dot_format():
    out = erd_exporters.export(_graph(), "dot")
    assert out.startswith("digraph erd {")
    assert '-> "entity.shop.customer"' in out


def test_mermaid_keys_mode_has_no_amount_line():
    out = erd_exporters.export(_graph(), "mermaid", column_mode="keys")
    assert out.startswith("erDiagram")
    assert not any("amount" in line for line in out.splitlines())