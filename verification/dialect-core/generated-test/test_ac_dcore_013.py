# hotdocs-criterion: sha256:a4ceebc831a243b14c36b13f48bf70fe4324508c879f57040db9fa468c13ac1a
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


def _setup_connection():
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
    names = [desc[0] for desc in cur.description]
    rows = [dict(zip(names, row)) for row in cur.fetchall()]
    return names, rows


def test_ac_dcore_013_introspect_duckdb_catalog():
    con = _setup_connection()
    d = dialect_core.BaseDialect()

    queries = d.introspection_queries(["CORE"])
    assert set(queries.keys()) == set(EXPECTED_COLUMNS.keys())

    rows = {}
    for qname, sql in queries.items():
        names, qrows = _run(con, sql)
        assert names == EXPECTED_COLUMNS[qname], (qname, names)
        rows[qname] = qrows

    catalog = d.build_catalog(rows)
    nodes = field(catalog, "nodes")
    assert set(nodes.keys()) == {"table.core.customers", "table.core.orders"}

    customers = nodes["table.core.customers"]
    orders = nodes["table.core.orders"]

    assert field(customers, "description") == ""
    assert field(orders, "description") == ""

    # orders columns
    cols = field(orders, "columns")
    assert [field(c, "name") for c in cols] == ["id", "customer_id", "amount"]
    assert [field(c, "type") for c in cols] == ["integer", "integer", "decimal(10,2)"]
    assert [bool(field(c, "nullable")) for c in cols] == [False, True, False]
    assert [field(c, "default") for c in cols] == [None, None, "0"]
    assert [field(c, "description") for c in cols] == ["", "", ""]

    # customers keys
    cpk = field(customers, "primary_key")
    assert cpk is not None
    assert list(field(cpk, "columns")) == ["id"]
    cuks = field(customers, "unique_keys")
    assert len(cuks) == 1
    assert list(field(cuks[0], "columns")) == ["email"]

    # orders keys and foreign keys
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

    # checks
    checks = field(orders, "checks")
    assert any("amount >= 0" in field(ck, "expression") for ck in checks), checks

    # indexes
    assert list(field(customers, "indexes")) == []
    assert list(field(orders, "indexes")) == []


def test_ac_dcore_013_database_prefix_on_information_schema():
    d = dialect_core.BaseDialect()
    queries = d.introspection_queries(["core"], "wh")
    assert set(queries.keys()) == set(EXPECTED_COLUMNS.keys())
    assert len(queries) == 6

    total = 0
    for qname, sql in queries.items():
        for m in re.finditer("information_schema", sql, flags=re.IGNORECASE):
            total += 1
            start = m.start()
            assert start >= 3, (qname, sql)
            assert sql[start - 3:start] == "wh.", (qname, sql)
    assert total > 0