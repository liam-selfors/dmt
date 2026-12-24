# hotdocs-criterion: sha256:2dcab75f97bd334722e519b2e131120e9ab9e381dde5e3363ca9f2b761c46840
import re

import pytest

import dialect_core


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

OPTIONAL_TRAILING = {"foreign_keys": ["is_validated"], "checks": ["is_validated"]}


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _connection():
    duckdb = pytest.importorskip("duckdb")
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


def test_ac_dcore_013_build_catalog_from_duckdb():
    con = _connection()
    d = dialect_core.BaseDialect()
    queries = d.introspection_queries(["CORE"])
    assert set(queries.keys()) == set(QUERY_COLUMNS.keys())

    rows = {}
    for name, sql in queries.items():
        cur = con.execute(sql)
        names = [desc[0] for desc in cur.description]
        expected = QUERY_COLUMNS[name]
        allowed = [expected]
        if name in OPTIONAL_TRAILING:
            allowed.append(expected + OPTIONAL_TRAILING[name])
        assert names in allowed, (name, names)
        rows[name] = [dict(zip(names, r)) for r in cur.fetchall()]

    catalog = d.build_catalog(rows)
    nodes = field(catalog, "nodes")
    assert set(nodes.keys()) == {"table.core.customers", "table.core.orders"}
    for node in nodes.values():
        assert field(node, "description") == ""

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
    assert any("amount >= 0" in field(ck, "expression") for ck in checks), checks

    for node in nodes.values():
        assert list(field(node, "indexes")) == []


def test_ac_dcore_013_queries_with_database_prefix():
    d = dialect_core.BaseDialect()
    queries = d.introspection_queries(["core"], "wh")
    assert set(queries.keys()) == set(QUERY_COLUMNS.keys())
    for name, sql in queries.items():
        lower = sql.lower()
        for m in re.finditer("information_schema", lower):
            start = m.start()
            assert start >= 3 and lower[start - 3:start] == "wh.", (name, sql)