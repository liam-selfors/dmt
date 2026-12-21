# hotdocs-criterion: sha256:d2d51771d26bcdd344a628ec4885109ab0d0e23c06a1f1ce2f38ffd121b9261b
"""AC-DCORE-008: build_catalog builds a catalog Manifest from introspection rows."""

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


def test_ac_dcore_008_build_catalog_from_rows():
    dialect = dialect_core.BaseDialect()
    manifest = dialect.build_catalog(_rows())

    nodes = field(manifest, "nodes")
    assert "table.core.orders" in nodes
    node = nodes["table.core.orders"]

    columns = list(field(node, "columns"))
    assert [field(c, "name") for c in columns] == ["id", "note"]
    id_col, note_col = columns

    assert field(id_col, "type") == "bigint"
    assert field(id_col, "nullable") is False
    assert field(id_col, "identity") is True

    assert field(note_col, "type") == "string(20)"
    note_meta = field(note_col, "meta")
    assert field(note_meta, "physical_type") == "VARCHAR(20)"
    assert field(note_col, "default") == "'x'"
    assert field(note_col, "description") == "a note"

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