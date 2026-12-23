# hotdocs-criterion: sha256:c74a35477e77bf1cb6588ab287d4b20fae17ac78c91289801aab62a7ddd275a7
"""AC-DCORE-008: build_catalog builds a table node from catalog rows (R-DCORE-008)."""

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


def test_ac_dcore_008_build_catalog_table_node():
    dialect = dialect_core.BaseDialect()
    catalog = dialect.build_catalog(_rows())

    nodes = field(catalog, "nodes")
    assert "table.core.orders" in nodes
    node = nodes["table.core.orders"]

    columns = list(field(node, "columns"))
    names = [field(c, "name") for c in columns]
    assert names == ["id", "note"]
    by_name = {field(c, "name"): c for c in columns}

    col_id = by_name["id"]
    assert field(col_id, "type") == "bigint"
    assert field(col_id, "nullable") is False
    assert field(col_id, "identity") is True

    col_note = by_name["note"]
    assert field(col_note, "type") == "string(20)"
    meta = field(col_note, "meta")
    assert field(meta, "physical_type") == "VARCHAR(20)"
    assert field(col_note, "default") == "'x'"
    assert field(col_note, "description") == "a note"

    pk = field(node, "primary_key")
    assert pk is not None
    assert field(pk, "name") == "pk_orders"
    assert list(field(pk, "columns")) == ["id"]

    fks = list(field(node, "foreign_keys"))
    assert len(fks) == 1
    fk = fks[0]
    assert field(fk, "name") == "fk_orders_c"
    assert field(fk, "ref_unique_id") == "table.core.customer"
    assert field(fk, "on_delete") == "set_null"
    assert field(fk, "on_update") == "no_action"