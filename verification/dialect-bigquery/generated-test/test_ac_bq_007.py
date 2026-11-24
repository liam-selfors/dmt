# hotdocs-criterion: sha256:24b410700ee4ddf77fe2f0aa9a67d3da8ac1720d47eef77585845ff201305a2f
import dialect_bigquery


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _rows():
    return {
        "tables": [
            {"table_schema": "core", "table_name": "orders", "comment": "\"Orders\""},
        ],
        "columns": [
            {
                "table_schema": "core",
                "table_name": "orders",
                "column_name": "id",
                "ordinal_position": 1,
                "data_type": "INT64",
                "is_nullable": "NO",
                "column_default": None,
                "comment": None,
                "is_identity": "NO",
            },
            {
                "table_schema": "core",
                "table_name": "orders",
                "column_name": "amount",
                "ordinal_position": 2,
                "data_type": "NUMERIC(10, 2)",
                "is_nullable": "YES",
                "column_default": None,
                "comment": None,
                "is_identity": "NO",
            },
            {
                "table_schema": "core",
                "table_name": "orders",
                "column_name": "tags",
                "ordinal_position": 3,
                "data_type": "ARRAY<STRUCT<a INT64>>",
                "is_nullable": "YES",
                "column_default": None,
                "comment": None,
                "is_identity": "NO",
            },
        ],
        "key_constraints": [
            {
                "table_schema": "core",
                "table_name": "orders",
                "constraint_name": "orders.pk$",
                "constraint_type": "PRIMARY KEY",
                "column_name": "id",
                "ordinal_position": 1,
            },
        ],
    }


def test_ac_bq_007_build_catalog_unquotes_description_and_parses_types():
    d = dialect_bigquery.dialect()
    catalog = d.build_catalog(_rows())

    nodes = field(catalog, "nodes")
    assert "table.core.orders" in nodes
    node = nodes["table.core.orders"]

    assert field(node, "description") == "Orders"

    columns = field(node, "columns")
    assert [field(c, "name") for c in columns] == ["id", "amount", "tags"]
    assert [field(c, "type") for c in columns] == [
        "bigint",
        "decimal(10,2)",
        "array<struct<a:bigint>>",
    ]

    pk = field(node, "primary_key")
    assert pk is not None
    assert field(pk, "name") == "orders.pk$"
    assert list(field(pk, "columns")) == ["id"]