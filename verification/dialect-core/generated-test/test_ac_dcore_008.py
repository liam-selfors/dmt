# hotdocs-criterion: sha256:60c8324010c521558804749207d1689e8636644d93cfc0f7d316cad9385279b0
"""AC-DCORE-008: build_catalog on BaseDialect builds a table node with
columns, primary key and foreign key exactly as CatalogRows.md states."""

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
    catalog = dialect_core.BaseDialect().build_catalog(_rows())
    nodes = field(catalog, "nodes")
    assert "table.core.orders" in nodes, list(nodes)
    return nodes["table.core.orders"]


def _columns_by_name(node):
    cols = field(node, "columns")
    return [field(c, "name") for c in cols], {field(c, "name"): c for c in cols}


def test_columns_in_ordinal_order():
    names, _ = _columns_by_name(_node())
    assert names == ["id", "note"]


def test_id_column():
    _, cols = _columns_by_name(_node())
    col = cols["id"]
    assert field(col, "type") == "bigint"
    assert field(col, "nullable") is False
    assert field(col, "identity") is True


def test_note_column():
    _, cols = _columns_by_name(_node())
    col = cols["note"]
    assert field(col, "type") == "string(20)"
    meta = field(col, "meta")
    assert field(meta, "physical_type") == "VARCHAR(20)"
    assert field(col, "default") == "'x'"
    assert field(col, "description") == "a note"


def test_primary_key():
    pk = field(_node(), "primary_key")
    assert pk is not None
    assert field(pk, "name") == "pk_orders"
    assert list(field(pk, "columns")) == ["id"]


def test_foreign_key():
    fks = field(_node(), "foreign_keys")
    assert len(fks) == 1
    fk = fks[0]
    assert field(fk, "name") == "fk_orders_c"
    assert list(field(fk, "columns")) == ["id"]
    assert field(fk, "ref_unique_id") == "table.core.customer"
    assert list(field(fk, "referenced_columns")) == ["id"]
    assert field(fk, "on_delete") == "set_null"
    assert field(fk, "on_update") == "no_action"