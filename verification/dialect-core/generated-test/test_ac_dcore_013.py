# hotdocs-criterion: sha256:117e88d88293c75eb581c76db6c83602b2cbffa81f4cabfd5a82cca32ed85f6d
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


def _connection():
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


def _run_all(con, queries):
    rows = {}
    names_by_query = {}
    for qname, sql in queries.items():
        cur = con.execute(sql)
        names = [d[0] for d in cur.description]
        names_by_query[qname] = names
        rows[qname] = [dict(zip(names, r)) for r in cur.fetchall()]
    return rows, names_by_query


def test_ac_dcore_013_introspect_duckdb_round_trip():
    d = dialect_core.BaseDialect()
    con = _connection()
    try:
        queries = d.introspection_queries(["CORE"])
        rows, names_by_query = _run_all(con, queries)
    finally:
        pass

    # Each query's column names are exactly those CatalogRows.md lists, in order.
    assert set(names_by_query) == set(EXPECTED_COLUMNS)
    for qname, expected in EXPECTED_COLUMNS.items():
        assert names_by_query[qname] == expected, qname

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

    con.close()


def test_ac_dcore_013_introspection_queries_with_database_prefix():
    d = dialect_core.BaseDialect()
    queries = d.introspection_queries(["core"], "wh")
    assert set(queries.keys()) == set(EXPECTED_COLUMNS)

    total = 0
    for qname, sql in queries.items():
        lowered = sql.lower()
        needle = "information_schema"
        start = 0
        while True:
            idx = lowered.find(needle, start)
            if idx < 0:
                break
            total += 1
            assert idx >= 3 and lowered[idx - 3:idx] == "wh.", (qname, sql)
            start = idx + len(needle)
    assert total > 0