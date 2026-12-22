# hotdocs-criterion: sha256:b1666d7c1cd97f58c08c20fd0dc660ffdfa31e24c5fd365e1edb5909d009100d
"""AC-DCORE-013: BaseDialect introspection queries and build_catalog (R-DCORE-008)."""

import re

import pytest

import dialect_core

duckdb = pytest.importorskip("duckdb")


QUERY_COLUMNS = {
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

# Columns CatalogRows.md documents as optional for a query.
OPTIONAL_COLUMNS = {
    "foreign_keys": {"is_validated", "constraint_id"},
    "key_constraints": {"constraint_id"},
    "checks": {"is_validated"},
}


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def make_connection():
    con = duckdb.connect(":memory:")
    con.execute("CREATE SCHEMA core")
    con.execute("CREATE SCHEMA other")
    con.execute(
        "CREATE TABLE core.customers (id INTEGER NOT NULL PRIMARY KEY, email VARCHAR UNIQUE)"
    )
    con.execute(
        "CREATE TABLE core.orders (id INTEGER NOT NULL PRIMARY KEY, "
        "customer_id INTEGER REFERENCES core.customers (id), "
        "amount DECIMAL(10,2) DEFAULT 0 NOT NULL CHECK (amount >= 0))"
    )
    con.execute("CREATE TABLE other.junk (x INTEGER)")
    return con


def run_queries(con, queries):
    names_by_query = {}
    rows_by_query = {}
    for qname, sql in queries.items():
        cur = con.execute(sql)
        names = [d[0] for d in cur.description]
        names_by_query[qname] = names
        rows_by_query[qname] = [dict(zip(names, r)) for r in cur.fetchall()]
    return names_by_query, rows_by_query


@pytest.fixture
def catalog_result():
    con = make_connection()
    d = dialect_core.BaseDialect()
    queries = d.introspection_queries(["CORE"])
    names_by_query, rows = run_queries(con, queries)
    manifest = d.build_catalog(rows)
    return names_by_query, manifest


def test_query_column_names_match_catalog_rows(catalog_result):
    names_by_query, _ = catalog_result
    assert set(names_by_query) == set(QUERY_COLUMNS)
    for qname, expected in QUERY_COLUMNS.items():
        got = names_by_query[qname]
        optional = OPTIONAL_COLUMNS.get(qname, set())
        extras = [n for n in got if n not in expected]
        assert set(extras) <= optional, (qname, got)
        assert [n for n in got if n in expected] == expected, (qname, got)
        assert [n for n in got if n not in optional] == expected, (qname, got)


def get_nodes(manifest):
    return field(manifest, "nodes")


def test_nodes_are_core_tables(catalog_result):
    _, manifest = catalog_result
    nodes = get_nodes(manifest)
    assert set(nodes) == {"table.core.customers", "table.core.orders"}
    for node in nodes.values():
        assert field(node, "description") == ""


def test_orders_columns(catalog_result):
    _, manifest = catalog_result
    orders = get_nodes(manifest)["table.core.orders"]
    cols = field(orders, "columns")
    assert [field(c, "name") for c in cols] == ["id", "customer_id", "amount"]
    assert [field(c, "type") for c in cols] == ["integer", "integer", "decimal(10,2)"]
    assert [field(c, "nullable") for c in cols] == [False, True, False]
    assert [field(c, "default") for c in cols] == [None, None, "0"]
    assert [field(c, "description") for c in cols] == ["", "", ""]


def test_customers_keys(catalog_result):
    _, manifest = catalog_result
    customers = get_nodes(manifest)["table.core.customers"]
    pk = field(customers, "primary_key")
    assert pk is not None
    assert list(field(pk, "columns")) == ["id"]
    uks = field(customers, "unique_keys")
    assert len(uks) == 1
    assert list(field(uks[0], "columns")) == ["email"]


def test_orders_keys_and_foreign_key(catalog_result):
    _, manifest = catalog_result
    orders = get_nodes(manifest)["table.core.orders"]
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


def test_orders_check_and_no_indexes(catalog_result):
    _, manifest = catalog_result
    nodes = get_nodes(manifest)
    orders = nodes["table.core.orders"]
    checks = field(orders, "checks")
    assert any("amount >= 0" in field(c, "expression") for c in checks), [
        field(c, "expression") for c in checks
    ]
    for node in nodes.values():
        assert list(field(node, "indexes")) == []


def test_introspection_queries_with_database_prefix():
    d = dialect_core.BaseDialect()
    queries = d.introspection_queries(["core"], "wh")
    assert set(queries) == set(QUERY_COLUMNS)
    total = 0
    for qname, sql in queries.items():
        for m in re.finditer("information_schema", sql, flags=re.IGNORECASE):
            total += 1
            start = m.start()
            assert start >= 3 and sql[start - 3:start] == "wh.", (qname, sql)
    assert total > 0