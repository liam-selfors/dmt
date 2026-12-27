# hotdocs-criterion: sha256:0694200b0071977f4f7dfbe378e233ae557ccb964adbc6d891e503c92890e535
"""AC-DCORE-008: build_catalog on BaseDialect builds a table node from catalog rows."""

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


def _node():
    dialect = dialect_core.BaseDialect()
    catalog = dialect.build_catalog(_rows())
    nodes = field(catalog, "nodes")
    assert "table.core.orders" in nodes
    return nodes["table.core.orders"]


def _columns_by_name(node):
    cols = field(node, "columns")
    return [field(c, "name") for c in cols], {field(c, "name"): c for c in cols}


def test_columns_in_ordinal_order():
    node = _node()
    names, _ = _columns_by_name(node)
    assert names == ["id", "note"]


def test_id_column():
    node = _node()
    _, cols = _columns_by_name(node)
    col = cols["id"]
    assert field(col, "type") == "bigint"
    assert field(col, "nullable") is False
    assert field(col, "identity") is True


def test_note_column():
    node = _node()
    _, cols = _columns_by_name(node)
    col = cols["note"]
    assert field(col, "type") == "string(20)"
    meta = field(col, "meta")
    assert meta["physical_type"] == "VARCHAR(20)"
    assert field(col, "default") == "'x'"
    assert field(col, "description") == "a note"


def test_primary_key():
    node = _node()
    pk = field(node, "primary_key")
    assert pk is not None
    assert field(pk, "name") == "pk_orders"
    assert list(field(pk, "columns")) == ["id"]


def test_foreign_key():
    node = _node()
    fks = field(node, "foreign_keys")
    by_name = {field(fk, "name"): fk for fk in fks}
    assert "fk_orders_c" in by_name
    fk = by_name["fk_orders_c"]
    assert field(fk, "ref_unique_id") == "table.core.customer"
    assert field(fk, "on_delete") == "set_null"
    assert field(fk, "on_update") == "no_action"