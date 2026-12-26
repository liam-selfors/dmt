# hotdocs-criterion: sha256:39082b08718c020e70af0da47565961c08fc7cb6f258fb8e7c7f56184ee1873f
import re

import pytest

import dialect_core

duckdb = pytest.importorskip("duckdb")


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


SIX = ["tables", "columns", "key_constraints", "foreign_keys", "checks", "indexes"]

REQUIRED_COLUMNS = {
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
    "extensions": ["name", "schema"],
    "opclasses": ["name", "schema", "method", "is_visible"],
    "schemas": ["schema_name"],
}

OPTIONAL_COLUMNS = {
    "foreign_keys": ["is_validated"],
    "checks": ["is_validated"],
    "indexes": ["method", "opclass"],
}

OPTIONAL_QUERIES = {"extensions", "opclasses", "schemas"}


def check_columns(name, cols):
    required = REQUIRED_COLUMNS[name]
    assert cols[: len(required)] == required, (name, cols)
    rest = cols[len(required):]
    optional = OPTIONAL_COLUMNS.get(name, [])
    # any trailing columns must be documented optional ones, in documented order
    positions = []
    for c in rest:
        assert c in optional, (name, cols)
        positions.append(optional.index(c))
    assert positions == sorted(positions) and len(set(positions)) == len(positions), (name, cols)


@pytest.fixture
def con():
    c = duckdb.connect(":memory:")
    c.execute("CREATE SCHEMA core")
    c.execute("CREATE SCHEMA other")
    c.execute(
        "CREATE TABLE core.customers (id INTEGER NOT NULL PRIMARY KEY, email VARCHAR UNIQUE)"
    )
    c.execute(
        "CREATE TABLE core.orders (id INTEGER NOT NULL PRIMARY KEY, "
        "customer_id INTEGER REFERENCES core.customers (id), "
        "amount DECIMAL(10,2) DEFAULT 0 NOT NULL CHECK (amount >= 0))"
    )
    c.execute("CREATE TABLE other.junk (x INTEGER)")
    yield c
    c.close()


def run_all(con, queries):
    rows = {}
    colnames = {}
    for name, sql in queries.items():
        cur = con.execute(sql)
        cols = [desc[0] for desc in cur.description]
        colnames[name] = cols
        rows[name] = [dict(zip(cols, r)) for r in cur.fetchall()]
    return rows, colnames


def test_build_catalog_from_duckdb(con):
    d = dialect_core.BaseDialect()
    queries = d.introspection_queries(["CORE"])
    for name in SIX:
        assert name in queries, name
    for name in queries:
        assert name in SIX or name in OPTIONAL_QUERIES, name

    rows, colnames = run_all(con, queries)
    for name, cols in colnames.items():
        check_columns(name, cols)

    catalog = d.build_catalog(rows)
    nodes = field(catalog, "nodes")
    assert set(nodes.keys()) == {"table.core.customers", "table.core.orders"}
    for uid, node in nodes.items():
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
    assert any("amount >= 0" in field(k, "expression") for k in checks), checks

    for uid, node in nodes.items():
        assert list(field(node, "indexes")) == [], uid


def test_introspection_queries_with_database_prefix():
    d = dialect_core.BaseDialect()
    queries = d.introspection_queries(["core"], "wh")
    for name in SIX:
        assert name in queries, name
    for name in queries:
        assert name in SIX or name in OPTIONAL_QUERIES, name
    total = 0
    for name, sql in queries.items():
        for m in re.finditer(r"information_schema", sql, re.IGNORECASE):
            total += 1
            assert sql[max(0, m.start() - 3):m.start()] == "wh.", (name, sql)
    assert total > 0