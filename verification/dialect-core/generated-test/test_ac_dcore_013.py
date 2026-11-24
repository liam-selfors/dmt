# hotdocs-criterion: sha256:7516dad51bbef92a52043747ee6237e623301d96a34e9da0cd01657383cf81a9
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


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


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


def run_queries(con, queries):
    rows = {}
    columns_by_query = {}
    for qname, sql in queries.items():
        cur = con.execute(sql)
        names = [d[0] for d in cur.description]
        columns_by_query[qname] = names
        rows[qname] = [dict(zip(names, r)) for r in cur.fetchall()]
    return rows, columns_by_query


def test_build_catalog_from_duckdb(con):
    d = dialect_core.BaseDialect()
    queries = d.introspection_queries(["CORE"])
    assert set(queries.keys()) == set(QUERY_COLUMNS.keys())

    rows, columns_by_query = run_queries(con, queries)
    for qname, expected in QUERY_COLUMNS.items():
        assert columns_by_query[qname] == expected, qname

    catalog = d.build_catalog(rows)
    nodes = field(catalog, "nodes")
    assert set(nodes.keys()) == {"table.core.customers", "table.core.orders"}
    for node in nodes.values():
        assert field(node, "description") == ""

    orders = nodes["table.core.orders"]
    customers = nodes["table.core.customers"]

    ocols = field(orders, "columns")
    assert [field(c, "name") for c in ocols] == ["id", "customer_id", "amount"]
    assert [field(c, "type") for c in ocols] == ["integer", "integer", "decimal(10,2)"]
    assert [field(c, "nullable") for c in ocols] == [False, True, False]
    assert [field(c, "default") for c in ocols] == [None, None, "0"]
    assert [field(c, "description") for c in ocols] == ["", "", ""]

    cpk = field(customers, "primary_key")
    assert cpk is not None
    assert list(field(cpk, "columns")) == ["id"]
    cuks = field(customers, "unique_keys")
    assert len(cuks) == 1
    assert list(field(cuks[0], "columns")) == ["email"]

    opk = field(orders, "primary_key")
    assert opk is not None
    assert list(field(opk, "columns")) == ["id"]
    ofks = field(orders, "foreign_keys")
    assert len(ofks) == 1
    fk = ofks[0]
    assert list(field(fk, "columns")) == ["customer_id"]
    assert field(fk, "ref_unique_id") == "table.core.customers"
    assert list(field(fk, "referenced_columns")) == ["id"]
    assert field(fk, "on_delete") == "no_action"
    assert field(fk, "on_update") == "no_action"

    ochecks = field(orders, "checks")
    assert any("amount >= 0" in field(ck, "expression") for ck in ochecks)

    for node in nodes.values():
        assert list(field(node, "indexes")) == []


def test_introspection_queries_with_database_prefix():
    d = dialect_core.BaseDialect()
    queries = d.introspection_queries(["core"], "wh")
    assert set(queries.keys()) == set(QUERY_COLUMNS.keys())
    total = 0
    for qname, sql in queries.items():
        for m in re.finditer(r"information_schema", sql, re.IGNORECASE):
            total += 1
            start = m.start()
            assert start >= 3, (qname, sql)
            assert sql[start - 3:start] == "wh.", (qname, sql)
    assert total > 0