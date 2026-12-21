# hotdocs-criterion: sha256:970a4a70df307053e7dfc3366fcae8e29d6d63dfbc08a056966534f5b5733929
"""AC-DCORE-013: introspection_queries / build_catalog round trip over DuckDB."""

import re

import duckdb
import pytest

import dialect_core


EXPECTED_COLUMNS = {
    "tables": ["table_schema", "table_name", "comment"],
    "columns": [
        "table_schema",
        "table_name",
        "column_name",
        "ordinal_position",
        "data_type",
        "is_nullable",
        "column_default",
        "comment",
        "is_identity",
    ],
    "key_constraints": [
        "table_schema",
        "table_name",
        "constraint_name",
        "constraint_type",
        "column_name",
        "ordinal_position",
    ],
    "foreign_keys": [
        "table_schema",
        "table_name",
        "constraint_name",
        "column_name",
        "ordinal_position",
        "ref_schema",
        "ref_table",
        "ref_column",
        "on_delete",
        "on_update",
    ],
    "checks": ["table_schema", "table_name", "constraint_name", "check_clause"],
    "indexes": [
        "table_schema",
        "table_name",
        "index_name",
        "is_unique",
        "column_name",
        "ordinal_position",
    ],
}

# Queries that may carry a trailing optional `is_validated` column.
OPTIONAL_VALIDATED = {"foreign_keys", "checks"}


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _make_connection():
    con = duckdb.connect(":memory:")
    con.execute("CREATE SCHEMA core")
    con.execute("CREATE SCHEMA other")
    con.execute(
        "CREATE TABLE core.customers (id INTEGER NOT NULL PRIMARY KEY, "
        "email VARCHAR UNIQUE)"
    )
    con.execute(
        "CREATE TABLE core.orders (id INTEGER NOT NULL PRIMARY KEY, "
        "customer_id INTEGER REFERENCES core.customers (id), "
        "amount DECIMAL(10,2) DEFAULT 0 NOT NULL CHECK (amount >= 0))"
    )
    con.execute("CREATE TABLE other.junk (x INTEGER)")
    return con


def _run(con, sql):
    res = con.execute(sql)
    names = [d[0] for d in res.description]
    rows = [dict(zip(names, r)) for r in res.fetchall()]
    return names, rows


@pytest.fixture
def catalog_run():
    con = _make_connection()
    d = dialect_core.BaseDialect()
    queries = d.introspection_queries(["CORE"])
    names_by_query = {}
    rows_by_query = {}
    for qname, sql in queries.items():
        names, rows = _run(con, sql)
        names_by_query[qname] = names
        rows_by_query[qname] = rows
    catalog = d.build_catalog(rows_by_query)
    con.close()
    return queries, names_by_query, catalog


def _nodes(catalog):
    return field(catalog, "nodes")


def test_query_column_names_match_catalog_rows(catalog_run):
    queries, names_by_query, _ = catalog_run
    assert set(queries.keys()) == set(EXPECTED_COLUMNS.keys())
    for qname, expected in EXPECTED_COLUMNS.items():
        got = names_by_query[qname]
        if qname in OPTIONAL_VALIDATED and got == expected + ["is_validated"]:
            continue
        assert got == expected, (qname, got)


def test_nodes_are_exactly_core_tables(catalog_run):
    _, _, catalog = catalog_run
    nodes = _nodes(catalog)
    assert set(nodes.keys()) == {"table.core.customers", "table.core.orders"}
    for uid, node in nodes.items():
        assert field(node, "description") == "", uid


def test_orders_columns(catalog_run):
    _, _, catalog = catalog_run
    orders = _nodes(catalog)["table.core.orders"]
    cols = field(orders, "columns")
    assert [field(c, "name") for c in cols] == ["id", "customer_id", "amount"]
    assert [field(c, "type") for c in cols] == ["integer", "integer", "decimal(10,2)"]
    assert [field(c, "nullable") for c in cols] == [False, True, False]
    assert [field(c, "default") for c in cols] == [None, None, "0"]
    assert [field(c, "description") for c in cols] == ["", "", ""]


def test_customers_keys(catalog_run):
    _, _, catalog = catalog_run
    customers = _nodes(catalog)["table.core.customers"]
    pk = field(customers, "primary_key")
    assert pk is not None
    assert list(field(pk, "columns")) == ["id"]
    uks = field(customers, "unique_keys")
    assert len(uks) == 1
    assert list(field(uks[0], "columns")) == ["email"]


def test_orders_keys_and_foreign_key(catalog_run):
    _, _, catalog = catalog_run
    orders = _nodes(catalog)["table.core.orders"]
    pk = field(orders, "primary_key")
    assert pk is not None
    assert list(field(pk, "columns")) == ["id"]
    fks = field(orders, "foreign_keys")
    assert len(fks) == 1
    fk = fks[0]
    assert list(field(fk, "columns")) == ["customer_id"]
    assert field(fk, "ref_unique_id") == "table.core.customers"
    assert list(field(fk, "referenced_columns")) == ["id"]
    assert field(fk, "on_delete") == "no_action"
    assert field(fk, "on_update") == "no_action"


def test_orders_check_and_no_indexes(catalog_run):
    _, _, catalog = catalog_run
    nodes = _nodes(catalog)
    orders = nodes["table.core.orders"]
    checks = field(orders, "checks")
    assert any("amount >= 0" in field(c, "expression") for c in checks), [
        field(c, "expression") for c in checks
    ]
    for uid, node in nodes.items():
        assert list(field(node, "indexes")) == [], uid


def test_introspection_queries_with_database_prefix():
    d = dialect_core.BaseDialect()
    queries = d.introspection_queries(["core"], "wh")
    assert set(queries.keys()) == set(EXPECTED_COLUMNS.keys())
    total = 0
    for qname, sql in queries.items():
        for m in re.finditer("information_schema", sql, flags=re.IGNORECASE):
            total += 1
            start = m.start()
            assert start >= 3 and sql[start - 3:start] == "wh.", (qname, sql)
    assert total > 0