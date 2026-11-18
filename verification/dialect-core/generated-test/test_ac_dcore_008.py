# hotdocs-criterion: sha256:f1a41cab2e2c4acb5ddac74ae62c031bfd1a691dd9694688758e60b12c37e9b9
import dialect_core


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _rows():
    return {
        "tables": [
            {"table_schema": "core", "table_name": "orders", "comment": None},
        ],
        "columns": [
            # Deliberately listed out of ordinal order; build_catalog orders by ordinal_position.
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
    dialect = dialect_core.BaseDialect()
    catalog = dialect.build_catalog(_rows())
    assert field(catalog, "project_name") is None
    nodes = field(catalog, "nodes")
    assert "table.core.orders" in nodes
    return nodes["table.core.orders"]


def test_catalog_node_shape():
    node = _orders_node()
    assert field(node, "unique_id") == "table.core.orders"
    assert field(node, "resource_type") == "table"
    assert field(node, "description") == ""


def test_columns_in_ordinal_order_with_types_and_attributes():
    node = _orders_node()
    columns = field(node, "columns")
    assert [field(c, "name") for c in columns] == ["id", "note"]

    id_col, note_col = columns

    assert field(id_col, "type") == "bigint"
    assert field(id_col, "nullable") is False
    assert field(id_col, "identity") is True
    assert field(id_col, "default") is None
    assert field(id_col, "description") == ""
    assert field(field(id_col, "meta"), "physical_type") == "BIGINT"

    assert field(note_col, "type") == "string(20)"
    assert field(field(note_col, "meta"), "physical_type") == "VARCHAR(20)"
    assert field(note_col, "default") == "'x'"
    assert field(note_col, "description") == "a note"
    assert field(note_col, "nullable") is True
    assert field(note_col, "identity") is False


def test_primary_key():
    node = _orders_node()
    pk = field(node, "primary_key")
    assert pk is not None
    assert field(pk, "name") == "pk_orders"
    assert list(field(pk, "columns")) == ["id"]
    assert list(field(node, "unique_keys")) == []


def test_foreign_key():
    node = _orders_node()
    fks = field(node, "foreign_keys")
    assert len(fks) == 1
    fk = fks[0]
    assert field(fk, "name") == "fk_orders_c"
    assert list(field(fk, "columns")) == ["id"]
    assert field(fk, "ref_unique_id") == "table.core.customer"
    assert list(field(fk, "referenced_columns")) == ["id"]
    assert field(fk, "on_delete") == "set_null"
    assert field(fk, "on_update") == "no_action"


def test_missing_queries_contribute_nothing():
    node = _orders_node()
    assert list(field(node, "checks")) == []
    assert list(field(node, "indexes")) == []