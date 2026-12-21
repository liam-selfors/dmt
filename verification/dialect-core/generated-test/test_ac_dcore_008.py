# hotdocs-criterion: sha256:e3f615f49ef27edb6a3249f1f53f8b687d1eb473191ab0fb9c58838d2c80f837
"""AC-DCORE-008: build_catalog builds the catalog from introspection rows."""

import dialect_core


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _rows():
    return {
        "tables": [
            {"table_schema": "core", "table_name": "orders", "comment": None},
        ],
        "columns": [
            {
                "table_schema": "core",
                "table_name": "orders",
                "column_name": "id",
                "ordinal_position": 1,
                "data_type": "bigint",
                "is_nullable": "NO",
                "column_default": None,
                "comment": None,
                "is_identity": "YES",
            },
            {
                "table_schema": "core",
                "table_name": "orders",
                "column_name": "note",
                "ordinal_position": 2,
                "data_type": "varchar ( 20 )",
                "is_nullable": "YES",
                "column_default": "('x'::varchar)",
                "comment": "a note",
                "is_identity": "NO",
            },
        ],
        "key_constraints": [
            {
                "table_schema": "core",
                "table_name": "orders",
                "constraint_name": "pk_orders",
                "constraint_type": "PRIMARY KEY",
                "column_name": "id",
                "ordinal_position": 1,
            },
        ],
        "foreign_keys": [
            {
                "table_schema": "core",
                "table_name": "orders",
                "constraint_name": "fk_orders_c",
                "column_name": "id",
                "ordinal_position": 1,
                "ref_schema": "core",
                "ref_table": "customer",
                "ref_column": "id",
                "on_delete": "SET NULL",
                "on_update": None,
            },
        ],
    }


def _build_node():
    catalog = dialect_core.BaseDialect().build_catalog(_rows())
    nodes = field(catalog, "nodes")
    assert "table.core.orders" in nodes
    return nodes["table.core.orders"]


def _columns_by_name(node):
    return {field(c, "name"): c for c in field(node, "columns")}


def test_node_has_columns_id_and_note_in_order():
    node = _build_node()
    names = [field(c, "name") for c in field(node, "columns")]
    assert names == ["id", "note"]


def test_id_column():
    column = _columns_by_name(_build_node())["id"]
    assert field(column, "type") == "bigint"
    assert field(column, "nullable") is False
    assert field(column, "identity") is True


def test_note_column():
    column = _columns_by_name(_build_node())["note"]
    assert field(column, "type") == "string(20)"
    meta = field(column, "meta")
    assert field(meta, "physical_type") == "VARCHAR(20)"
    assert field(column, "default") == "'x'"
    assert field(column, "description") == "a note"


def test_primary_key():
    node = _build_node()
    primary_key = field(node, "primary_key")
    assert primary_key is not None
    assert field(primary_key, "name") == "pk_orders"
    assert list(field(primary_key, "columns")) == ["id"]


def test_foreign_key():
    node = _build_node()
    foreign_keys = list(field(node, "foreign_keys"))
    assert len(foreign_keys) == 1
    foreign_key = foreign_keys[0]
    assert field(foreign_key, "name") == "fk_orders_c"
    assert field(foreign_key, "ref_unique_id") == "table.core.customer"
    assert field(foreign_key, "on_delete") == "set_null"
    assert field(foreign_key, "on_update") == "no_action"