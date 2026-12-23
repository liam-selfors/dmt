# hotdocs-criterion: sha256:08a8a48b6033b5ae26878bd21634398e265b7c9016c60721b4370bd3766b0ecf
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

# Queries whose result may additionally carry the optional trailing column.
OPTIONAL_TRAILING = {"foreign_keys": "is_validated", "checks": "is_validated"}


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
    rows = {}
    column_names = {}
    for name, sql in queries.items():
        cur = con.execute(sql)
        names = [d[0] for d in cur.description]
        column_names[name] = names
        rows[name] = [dict(zip(names, r)) for r in cur.fetchall()]
    return rows, column_names


def assert_columns_match(name, names):
    expected = EXPECTED_COLUMNS[name]
    allowed = [expected]
    if name in OPTIONAL_TRAILING:
        allowed.append(expected + [OPTIONAL_TRAILING[name]])
    assert names in allowed, (name, names)


def test_build_catalog_from_duckdb_introspection():
    d = dialect_core.BaseDialect()
    con = make_connection()
    queries = d.introspection_queries(["CORE"])
    assert set(queries.keys()) == set(EXPECTED_COLUMNS.keys())

    rows, column_names = run_queries(con, queries)
    for name in EXPECTED_COLUMNS:
        assert_columns_match(name, column_names[name])

    manifest = d.build_catalog(rows)
    nodes = field(manifest, "nodes")
    assert set(nodes.keys()) == {"table.core.customers", "table.core.orders"}

    for uid, node in nodes.items():
        assert field(node, "description") == ""
        assert list(field(node, "indexes")) == []

    orders = nodes["table.core.orders"]
    customers = nodes["table.core.customers"]

    cols = list(field(orders, "columns"))
    assert [field(c, "name") for c in cols] == ["id", "customer_id", "amount"]
    assert [field(c, "type") for c in cols] == ["integer", "integer", "decimal(10,2)"]
    assert [field(c, "nullable") for c in cols] == [False, True, False]
    assert [field(c, "default") for c in cols] == [None, None, "0"]
    assert [field(c, "description") for c in cols] == ["", "", ""]

    cpk = field(customers, "primary_key")
    assert cpk is not None
    assert list(field(cpk, "columns")) == ["id"]
    cuks = list(field(customers, "unique_keys"))
    assert len(cuks) == 1
    assert list(field(cuks[0], "columns")) == ["email"]

    opk = field(orders, "primary_key")
    assert opk is not None
    assert list(field(opk, "columns")) == ["id"]
    fks = list(field(orders, "foreign_keys"))
    assert len(fks) == 1
    fk = fks[0]
    assert list(field(fk, "columns")) == ["customer_id"]
    assert field(fk, "ref_unique_id") == "table.core.customers"
    assert list(field(fk, "referenced_columns")) == ["id"]
    assert field(fk, "on_delete") == "no_action"
    assert field(fk, "on_update") == "no_action"

    checks = list(field(orders, "checks"))
    assert any("amount >= 0" in field(ck, "expression") for ck in checks), [
        field(ck, "expression") for ck in checks
    ]


def test_introspection_queries_with_database_prefix():
    d = dialect_core.BaseDialect()
    queries = d.introspection_queries(["core"], "wh")
    assert set(queries.keys()) == set(EXPECTED_COLUMNS.keys())

    total = 0
    for name, sql in queries.items():
        for m in re.finditer("information_schema", sql, flags=re.IGNORECASE):
            total += 1
            start = m.start()
            assert sql[max(0, start - 3):start] == "wh.", (name, sql)
    assert total > 0