# hotdocs-criterion: sha256:7fcc632594698a349c7c57e38ca0ce0fc2ee03ea122ad3193a1c553b83612127
import re

import pytest

import dialect_core

duckdb = pytest.importorskip("duckdb")


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


EXPECTED_COLUMNS = {
    "tables": ["table_schema", "table_name", "comment"],
    "columns": [
        "table_schema", "table_name", "column_name", "ordinal_position",
        "data_type", "is_nullable", "column_default", "comment", "is_identity",
    ],
    "key_constraints": [
        "table_schema", "table_name", "constraint_name", "constraint_type",
        "column_name", "ordinal_position",
    ],
    "foreign_keys": [
        "table_schema", "table_name", "constraint_name", "column_name",
        "ordinal_position", "ref_schema", "ref_table", "ref_column",
        "on_delete", "on_update",
    ],
    "checks": ["table_schema", "table_name", "constraint_name", "check_clause"],
    "indexes": [
        "table_schema", "table_name", "index_name", "is_unique",
        "column_name", "ordinal_position",
    ],
}

# Columns CatalogRows.md allows a query to carry in addition to its listed ones.
OPTIONAL_COLUMNS = {
    "tables": set(),
    "columns": set(),
    "key_constraints": {"constraint_id"},
    "foreign_keys": {"is_validated", "constraint_id"},
    "checks": {"is_validated"},
    "indexes": set(),
}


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
    rows = {}
    names_by_query = {}
    for qname, sql in queries.items():
        cur = con.execute(sql)
        names = [d[0] for d in cur.description]
        names_by_query[qname] = names
        rows[qname] = [dict(zip(names, r)) for r in cur.fetchall()]
    return rows, names_by_query


def test_build_catalog_from_duckdb_introspection():
    con = make_connection()
    d = dialect_core.BaseDialect()

    queries = d.introspection_queries(["CORE"])
    assert set(queries.keys()) == set(EXPECTED_COLUMNS.keys())

    rows, names_by_query = run_queries(con, queries)

    # Each query's column names are exactly those CatalogRows.md lists, in order.
    for qname, expected in EXPECTED_COLUMNS.items():
        names = names_by_query[qname]
        optional = OPTIONAL_COLUMNS[qname]
        listed = [n for n in names if n not in optional]
        assert listed == expected, (qname, names)
        extras = [n for n in names if n in optional]
        assert len(extras) == len(set(extras)), (qname, names)

    catalog = d.build_catalog(rows)
    nodes = field(catalog, "nodes")

    assert set(nodes.keys()) == {"table.core.customers", "table.core.orders"}
    for uid, node in nodes.items():
        assert field(node, "description") == "", uid

    orders = nodes["table.core.orders"]
    customers = nodes["table.core.customers"]

    cols = field(orders, "columns")
    assert [field(c, "name") for c in cols] == ["id", "customer_id", "amount"]
    assert [field(c, "type") for c in cols] == ["integer", "integer", "decimal(10,2)"]
    assert [field(c, "nullable") for c in cols] == [False, True, False]
    assert [field(c, "default") for c in cols] == [None, None, "0"]
    assert [field(c, "description") for c in cols] == ["", "", ""]

    cpk = field(customers, "primary_key")
    assert cpk is not None
    assert list(field(cpk, "columns")) == ["id"]
    cuks = field(customers, "unique_keys")
    assert len(cuks) == 1
    assert list(field(cuks[0], "columns")) == ["email"]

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

    checks = field(orders, "checks")
    assert any("amount >= 0" in field(ck, "expression") for ck in checks), [
        field(ck, "expression") for ck in checks
    ]

    for uid, node in nodes.items():
        assert list(field(node, "indexes")) == [], uid


def test_introspection_queries_with_database_prefix():
    d = dialect_core.BaseDialect()
    queries = d.introspection_queries(["core"], "wh")
    assert set(queries.keys()) == set(EXPECTED_COLUMNS.keys())

    total = 0
    for qname, sql in queries.items():
        lower = sql.lower()
        for m in re.finditer(r"information_schema", lower):
            total += 1
            start = m.start()
            assert start >= 3 and lower[start - 3:start] == "wh.", (qname, sql)
    assert total > 0