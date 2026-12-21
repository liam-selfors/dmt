# hotdocs-criterion: sha256:e031c14d9a1d8280361575a0033dba8053f12a054703b2d1a310e6c894e2d838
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

OPTIONALLY_VALIDATED = {"foreign_keys", "checks"}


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
    cur = con.cursor()
    cur.execute(sql)
    raw = cur.fetchall()
    names = [desc[0] for desc in cur.description]
    rows = [dict(zip(names, r)) for r in raw]
    return names, rows


def test_introspect_duckdb_and_build_catalog():
    con = _make_connection()
    d = dialect_core.BaseDialect()
    queries = d.introspection_queries(["CORE"])
    assert set(queries.keys()) == set(EXPECTED_COLUMNS.keys())

    rows = {}
    for qname, sql in queries.items():
        names, qrows = _run(con, sql)
        expected = EXPECTED_COLUMNS[qname]
        if qname in OPTIONALLY_VALIDATED:
            assert names == expected or names == expected + ["is_validated"], (
                qname,
                names,
            )
        else:
            assert names == expected, (qname, names)
        rows[qname] = qrows

    catalog = d.build_catalog(rows)
    nodes = field(catalog, "nodes")
    assert set(nodes.keys()) == {"table.core.customers", "table.core.orders"}

    for node in nodes.values():
        assert field(node, "description") == ""
        assert list(field(node, "indexes")) == []

    orders = nodes["table.core.orders"]
    customers = nodes["table.core.customers"]

    cols = list(field(orders, "columns"))
    assert [field(c, "name") for c in cols] == ["id", "customer_id", "amount"]
    assert [field(c, "type") for c in cols] == ["integer", "integer", "decimal(10,2)"]
    nullables = [field(c, "nullable") for c in cols]
    assert [bool(v) for v in nullables] == [False, True, False]
    assert all(isinstance(v, bool) for v in nullables)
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


def test_introspection_queries_database_prefix():
    d = dialect_core.BaseDialect()
    queries = d.introspection_queries(["core"], "wh")
    assert set(queries.keys()) == set(EXPECTED_COLUMNS.keys())
    assert len(queries) == 6
    total = 0
    for qname, sql in queries.items():
        for m in re.finditer(r"information_schema", sql, flags=re.IGNORECASE):
            total += 1
            start = m.start()
            assert start >= 3 and sql[start - 3:start] == "wh.", (
                qname,
                sql[max(0, start - 10):start + 20],
            )
    assert total > 0