# hotdocs-criterion: sha256:a06d69cb65b53521c0b06ac1ebbb42e03766c22759254e943c27ed90de8622d1
"""AC-BQ-007: build_catalog unquotes option-string descriptions and parses
BigQuery data_type values such as NUMERIC(10, 2) and ARRAY<STRUCT<a INT64>>.

Covers: R-BQ-006
"""

import dialect_bigquery


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _rows():
    return {
        "tables": [
            {"table_schema": "core", "table_name": "orders", "comment": '"Orders"'},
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


def _orders_node():
    d = dialect_bigquery.dialect()
    catalog = d.build_catalog(_rows())
    nodes = field(catalog, "nodes")
    assert "table.core.orders" in nodes, sorted(nodes)
    return nodes["table.core.orders"]


def test_ac_bq_007_description_is_unquoted():
    node = _orders_node()
    assert field(node, "description") == "Orders"


def test_ac_bq_007_column_types_are_parsed():
    node = _orders_node()
    columns = field(node, "columns")
    assert [field(c, "name") for c in columns] == ["id", "amount", "tags"]
    assert [field(c, "type") for c in columns] == [
        "bigint",
        "decimal(10,2)",
        "array<struct<a:bigint>>",
    ]


def test_ac_bq_007_primary_key():
    node = _orders_node()
    pk = field(node, "primary_key")
    assert pk is not None
    assert field(pk, "name") == "orders.pk$"
    assert list(field(pk, "columns")) == ["id"]