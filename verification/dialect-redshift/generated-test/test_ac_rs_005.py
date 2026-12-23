# hotdocs-criterion: sha256:4e324333b75ccbb557f80f47bc9924654064e0344ec563b9d91f73cf6610270b
import dialect_redshift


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
                "column_default": '"identity"(1, 0, ...)',
                "comment": None,
                "is_identity": "YES",
            },
            {
                "table_schema": "core",
                "table_name": "orders",
                "column_name": "note",
                "ordinal_position": 2,
                "data_type": "character varying(20)",
                "is_nullable": "YES",
                "column_default": None,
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
    }


def test_ac_rs_005_introspection_queries_and_build_catalog():
    d = dialect_redshift.dialect()

    queries = d.introspection_queries(["core"])
    assert isinstance(queries, dict)
    all_sql = "\n".join(str(v) for v in queries.values()).lower()
    assert "information_schema.referential_constraints" in all_sql
    assert "pg_description" in all_sql

    catalog = d.build_catalog(_rows())
    nodes = field(catalog, "nodes")
    assert "table.core.orders" in nodes
    node = nodes["table.core.orders"]

    columns = field(node, "columns")
    by_name = {field(c, "name"): c for c in columns}
    assert [field(c, "name") for c in columns] == ["id", "note"]

    id_col = by_name["id"]
    assert field(id_col, "type") == "bigint"
    assert field(id_col, "identity") is True

    note_col = by_name["note"]
    assert field(note_col, "type") == "string(20)"
    assert field(note_col, "description") == "a note"

    pk = field(node, "primary_key")
    assert pk is not None
    assert field(pk, "name") == "pk_orders"
    assert list(field(pk, "columns")) == ["id"]