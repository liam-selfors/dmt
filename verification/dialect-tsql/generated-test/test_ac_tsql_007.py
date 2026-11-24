# hotdocs-criterion: sha256:78e6a2721ac24fc07b7abd9a874753d4d3c71319a49305a69e23011ec42f3e40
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
    all_sql = "\n".join(str(v) for v in queries.values())
    lowered = all_sql.lower()
    for needle in (
        "sys.key_constraints",
        "sys.foreign_key_columns",
        "sys.extended_properties",
        "ms_description",
    ):
        assert needle in lowered, needle + " not referenced by introspection queries"

    catalog = d.build_catalog(_rows())
    nodes = field(catalog, "nodes")
    assert "table.core.orders" in nodes
    node = nodes["table.core.orders"]

    assert field(node, "description") == "Orders"

    columns = field(node, "columns")
    by_name = {field(c, "name"): c for c in columns}
    assert [field(c, "name") for c in columns] == ["id", "note"]

    id_col = by_name["id"]
    assert field(id_col, "type") == "bigint"
    assert field(id_col, "identity") is True

    note_col = by_name["note"]
    assert field(note_col, "type") == "string(20)"
    assert field(note_col, "default") == "'x'"

    pk = field(node, "primary_key")
    assert pk is not None
    assert field(pk, "name") == "pk_orders"
    assert list(field(pk, "columns")) == ["id"]

    indexes = field(node, "indexes")
    index_names = [field(i, "name") for i in indexes]
    assert "ix_orders_note" in index_names
    ix = next(i for i in indexes if field(i, "name") == "ix_orders_note")
    assert list(field(ix, "columns")) == ["note"]