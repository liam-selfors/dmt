# hotdocs-criterion: sha256:58360eb4bddec15895712264d31a5a9584809109892fc2c1e367975581a155d2
"""AC-DCORE-013: BaseDialect introspection queries and build_catalog (R-DCORE-008)."""

import duckdb
import pytest

import dialect_core


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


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

# Columns CatalogRows.md documents as optional for a query.
OPTIONAL_COLUMNS = {
    "tables": set(),
    "columns": set(),
    "key_constraints": {"constraint_id"},
    "foreign_keys": {"is_validated", "constraint_id"},
    "checks": {"is_validated"},
    "indexes": set(),
}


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
    names = {}
    for qname, sql in queries.items():
        cur = con.cursor()
        cur.execute(sql)
        cols = [d[0] for d in cur.description]
        names[qname] = cols
        rows[qname] = [dict(zip(cols, r)) for r in cur.fetchall()]
        cur.close()
    return rows, names


def test_introspect_and_build_catalog(con):
    d = dialect_core.BaseDialect()
    queries = d.introspection_queries(["CORE"])
    assert set(queries.keys()) == set(EXPECTED_COLUMNS.keys())

    rows, names = run_queries(con, queries)

    # Each query's column names are exactly those CatalogRows.md lists, in order
    for qname, expected in EXPECTED_COLUMNS.items():
        got = names[qname]
        extras = [n for n in got if n not in expected]
        assert set(extras) <= OPTIONAL_COLUMNS[qname], (qname, got)
        required = [n for n in got if n in expected]
        assert required == expected, (qname, got)

    cat = d.build_catalog(rows)
    nodes = field(cat, "nodes")

    assert set(nodes.keys()) == {"table.core.customers", "table.core.orders"}
    for uid, node in nodes.items():
        assert field(node, "description") == "", uid
        assert list(field(node, "indexes")) == [], uid

    orders = nodes["table.core.orders"]
    customers = nodes["table.core.customers"]

    ocols = field(orders, "columns")
    assert [field(c, "name") for c in ocols] == ["id", "customer_id", "amount"]
    assert [field(c, "type") for c in ocols] == ["integer", "integer", "decimal(10,2)"]
    assert [field(c, "nullable") for c in ocols] == [False, True, False]
    assert [bool(field(c, "nullable")) for c in ocols] == [False, True, False]
    assert [field(c, "default") for c in ocols] == [None, None, "0"]
    assert [field(c, "description") for c in ocols] == ["", "", ""]

    # customers keys
    cpk = field(customers, "primary_key")
    assert cpk is not None
    assert list(field(cpk, "columns")) == ["id"]
    cuks = field(customers, "unique_keys")
    assert len(cuks) == 1
    assert list(field(cuks[0], "columns")) == ["email"]

    # orders keys and foreign key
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

    # orders check
    checks = field(orders, "checks")
    assert any("amount >= 0" in field(k, "expression") for k in checks), [
        field(k, "expression") for k in checks
    ]


def test_introspection_queries_with_database_prefix():
    d = dialect_core.BaseDialect()
    queries = d.introspection_queries(["core"], "wh")
    assert set(queries.keys()) == set(EXPECTED_COLUMNS.keys())

    total = 0
    for qname, sql in queries.items():
        lower = sql.lower()
        start = 0
        while True:
            i = lower.find("information_schema", start)
            if i < 0:
                break
            total += 1
            assert sql[max(0, i - 3):i] == "wh.", (qname, sql)
            start = i + len("information_schema")
    assert total > 0