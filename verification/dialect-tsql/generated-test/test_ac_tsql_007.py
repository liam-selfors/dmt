# hotdocs-criterion: sha256:8615f04b7da7980e49393850e09b429250855fb816ee5b10046ef8104a751e21
import dialect_tsql


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _rows():
    return {
        "tables": [
            {"table_schema": "core", "table_name": "orders", "comment": "Orders"},
        ],
        "columns": [
            {
                "table_schema": "core",
                "table_name": "orders",
                "column_name": "id",
                "ordinal_position": 1,
                "data_type": "BIGINT",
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
                "data_type": "NVARCHAR(20)",
                "is_nullable": "YES",
                "column_default": "(N'x')",
                "comment": None,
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
        "indexes": [
            {
                "table_schema": "core",
                "table_name": "orders",
                "index_name": "ix_orders_note",
                "is_unique": False,
                "column_name": "note",
                "ordinal_position": 1,
            },
        ],
    }


def test_ac_tsql_007_introspection_queries_and_build_catalog():
    d = dialect_tsql.dialect()

    queries = d.introspection_queries(["core"])
    assert isinstance(queries, dict)
    text = "\n".join(str(v) for v in queries.values()).lower()
    assert "sys.key_constraints" in text
    assert "sys.foreign_key_columns" in text
    assert "sys.extended_properties" in text
    assert "ms_description" in text

    catalog = d.build_catalog(_rows())
    nodes = field(catalog, "nodes")
    assert "table.core.orders" in nodes
    node = nodes["table.core.orders"]

    assert field(node, "description") == "Orders"

    columns = {field(c, "name"): c for c in field(node, "columns")}
    assert set(columns) == {"id", "note"}

    id_col = columns["id"]
    assert field(id_col, "type") == "bigint"
    assert field(id_col, "identity") is True

    note_col = columns["note"]
    assert field(note_col, "type") == "string(20)"
    assert field(note_col, "default") == "'x'"

    pk = field(node, "primary_key")
    assert pk is not None
    assert field(pk, "name") == "pk_orders"
    assert list(field(pk, "columns")) == ["id"]

    indexes = field(node, "indexes")
    names = [field(i, "name") for i in indexes]
    assert names == ["ix_orders_note"]
    ix = indexes[0]
    assert list(field(ix, "columns")) == ["note"]
    assert field(ix, "unique") is False