# hotdocs-criterion: sha256:c5968fad8a8b063cf6961c7f4bbf6ea6c13a3a7d862d6cc91e8044f41095b844
"""AC-DCORE-013: build_catalog over introspection_queries against DuckDB (R-DCORE-008)."""

import re

import duckdb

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


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _make_connection():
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


def _run(con, sql):
    cur = con.execute(sql)
    names = [d[0] for d in cur.description]
    rows = [dict(zip(names, row)) for row in cur.fetchall()]
    return names, rows


def test_build_catalog_from_duckdb_introspection():
    con = _make_connection()
    d = dialect_core.BaseDialect()

    queries = d.introspection_queries(["CORE"])
    assert set(queries.keys()) == set(EXPECTED_COLUMNS.keys())

    rows = {}
    for name, sql in queries.items():
        names, result = _run(con, sql)
        assert name in EXPECTED_COLUMNS, name
        assert names == EXPECTED_COLUMNS[name], (name, names)
        rows[name] = result

    catalog = d.build_catalog(rows)
    nodes = field(catalog, "nodes")
    assert set(nodes.keys()) == {"table.core.customers", "table.core.orders"}

    customers = nodes["table.core.customers"]
    orders = nodes["table.core.orders"]
    assert field(customers, "description") == ""
    assert field(orders, "description") == ""

    # Columns of orders
    cols = field(orders, "columns")
    assert [field(c, "name") for c in cols] == ["id", "customer_id", "amount"]
    assert [field(c, "type") for c in cols] == ["integer", "integer", "decimal(10,2)"]
    assert [field(c, "nullable") for c in cols] == [False, True, False]
    assert [field(c, "default") for c in cols] == [None, None, "0"]
    assert [field(c, "description") for c in cols] == ["", "", ""]

    # Keys of customers
    cpk = field(customers, "primary_key")
    assert cpk is not None
    assert list(field(cpk, "columns")) == ["id"]
    cuks = field(customers, "unique_keys")
    assert len(cuks) == 1
    assert list(field(cuks[0], "columns")) == ["email"]

    # Keys and foreign keys of orders
    opk = field(orders, "primary_key")
    assert opk is not None
    assert list(field(opk, "columns")) == ["id"]
    fks = field(orders, "foreign_keys")
    assert len(fks) == 1
    fk = fks[0]
    assert list(field(fk, "columns")) == ["customer_id"]
    assert field(fk, "ref_unique_id") == "table.core.customers"
    assert list(field(fk, "referenced_columns")) == ["id"]
    assert field(fk, "on_delete") == "no_action"
    assert field(fk, "on_update") == "no_action"

    # Checks of orders
    checks = field(orders, "checks")
    assert any("amount >= 0" in field(ck, "expression") for ck in checks), checks

    # No indexes
    assert list(field(customers, "indexes")) == []
    assert list(field(orders, "indexes")) == []


def test_introspection_queries_with_database_prefix():
    d = dialect_core.BaseDialect()
    queries = d.introspection_queries(["core"], "wh")
    assert set(queries.keys()) == set(EXPECTED_COLUMNS.keys())
    assert len(queries) == 6

    total = 0
    for name, sql in queries.items():
        for m in re.finditer(r"information_schema", sql, re.IGNORECASE):
            total += 1
            start = m.start()
            assert start >= 3 and sql[start - 3:start] == "wh.", (name, sql)
    assert total > 0