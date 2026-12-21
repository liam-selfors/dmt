# hotdocs-criterion: sha256:aebbdb449974883240fbad53413f57ff8997ba6b13b6ae761bc5d44a50ea332a
"""AC-DCORE-008: build_catalog builds a table node from catalog rows."""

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


def _orders_node():
    catalog = dialect_core.BaseDialect().build_catalog(_rows())
    nodes = field(catalog, "nodes")
    assert "table.core.orders" in nodes
    return nodes["table.core.orders"]


def test_columns_built_from_rows():
    node = _orders_node()
    columns = list(field(node, "columns"))
    assert [field(c, "name") for c in columns] == ["id", "note"]

    col_id, col_note = columns
    assert field(col_id, "type") == "bigint"
    assert field(col_id, "nullable") is False
    assert field(col_id, "identity") is True

    assert field(col_note, "type") == "string(20)"
    meta = field(col_note, "meta")
    assert field(meta, "physical_type") == "VARCHAR(20)"
    assert field(col_note, "default") == "'x'"
    assert field(col_note, "description") == "a note"


def test_primary_key_built_from_rows():
    node = _orders_node()
    pk = field(node, "primary_key")
    assert pk is not None
    assert field(pk, "name") == "pk_orders"
    assert list(field(pk, "columns")) == ["id"]


def test_foreign_key_built_from_rows():
    node = _orders_node()
    fks = list(field(node, "foreign_keys"))
    assert len(fks) == 1
    fk = fks[0]
    assert field(fk, "name") == "fk_orders_c"
    assert field(fk, "ref_unique_id") == "table.core.customer"
    assert field(fk, "on_delete") == "set_null"
    assert field(fk, "on_update") == "no_action"