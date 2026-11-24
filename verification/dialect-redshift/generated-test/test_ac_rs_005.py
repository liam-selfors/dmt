# hotdocs-criterion: sha256:7affc9608373e2833ffb35614c440e86e4dc4944f98d23d07e81c1770f2e4540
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

    col_id = by_name["id"]
    assert field(col_id, "type") == "bigint"
    assert field(col_id, "identity") is True

    col_note = by_name["note"]
    assert field(col_note, "type") == "string(20)"
    assert field(col_note, "description") == "a note"

    pk = field(node, "primary_key")
    assert pk is not None
    assert field(pk, "name") == "pk_orders"
    assert list(field(pk, "columns")) == ["id"]