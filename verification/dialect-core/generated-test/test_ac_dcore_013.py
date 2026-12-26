# hotdocs-criterion: sha256:1f2b9491496ff53feb76acaf7b90175f1bf96744012554d89dea1ee576816d52
"""AC-DCORE-013: BaseDialect introspection queries run on DuckDB and build_catalog (R-DCORE-008)."""

import re

import duckdb

import dialect_core


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


SIX = ["tables", "columns", "key_constraints", "foreign_keys", "checks", "indexes"]

REQUIRED = {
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
}

OPTIONAL = {
    "foreign_keys": ["is_validated"],
    "checks": ["is_validated"],
    "indexes": ["method", "opclass"],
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


def run_query(con, sql):
    cur = con.execute(sql)
    names = [d[0] for d in cur.description]
    rows = [dict(zip(names, r)) for r in cur.fetchall()]
    return names, rows


def allowed_column_lists(query_name):
    required = REQUIRED[query_name]
    optional = OPTIONAL.get(query_name, [])
    return [required + optional[:k] for k in range(len(optional) + 1)]


def test_ac_dcore_013_introspect_duckdb_and_build_catalog():
    d = dialect_core.BaseDialect()
    con = make_connection()

    queries = d.introspection_queries(["CORE"])
    assert isinstance(queries, dict)
    for name in SIX:
        assert name in queries, name

    rows = {}
    for qname, sql in queries.items():
        assert qname in REQUIRED, qname
        names, qrows = run_query(con, sql)
        assert names in allowed_column_lists(qname), (qname, names)
        rows[qname] = qrows

    catalog = d.build_catalog(rows)
    nodes = field(catalog, "nodes")
    assert set(nodes.keys()) == {"table.core.customers", "table.core.orders"}

    for uid, node in nodes.items():
        assert field(node, "description") == "", uid
        assert list(field(node, "indexes")) == [], uid

    orders = nodes["table.core.orders"]
    customers = nodes["table.core.customers"]

    cols = list(field(orders, "columns"))
    assert [field(c, "name") for c in cols] == ["id", "customer_id", "amount"]
    assert [field(c, "type") for c in cols] == ["integer", "integer", "decimal(10,2)"]
    assert [field(c, "nullable") for c in cols] == [False, True, False]
    assert [field(c, "default") for c in cols] == [None, None, "0"]
    assert [field(c, "description") for c in cols] == ["", "", ""]

    pk = field(customers, "primary_key")
    assert pk is not None
    assert list(field(pk, "columns")) == ["id"]
    uks = list(field(customers, "unique_keys"))
    assert len(uks) == 1
    assert list(field(uks[0], "columns")) == ["email"]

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


def test_ac_dcore_013_queries_with_database_prefix():
    d = dialect_core.BaseDialect()
    queries = d.introspection_queries(["core"], "wh")
    assert isinstance(queries, dict)
    assert set(queries.keys()) == set(SIX)
    for qname, sql in queries.items():
        matches = list(re.finditer(r"information_schema", sql, flags=re.IGNORECASE))
        assert matches, qname
        for m in matches:
            start = m.start()
            assert start >= 3 and sql[start - 3:start] == "wh.", (qname, sql)