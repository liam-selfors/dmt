# hotdocs-criterion: sha256:f1c6a10ea907140b27beac66f6fa1a928038e7222b1fb9349ba6421bba7d186a
import re

import duckdb
import pytest

import dialect_core


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


SIX = ["tables", "columns", "key_constraints", "foreign_keys", "checks", "indexes"]
OPTIONAL_QUERIES = ["extensions", "opclasses", "schemas"]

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


def _columns_match(query_name, names):
    required = REQUIRED_COLUMNS[query_name]
    if names[: len(required)] != required:
        return False
    rest = names[len(required):]
    optional = OPTIONAL_COLUMNS.get(query_name, [])
    # rest must be an in-order subsequence of the optional columns
    pos = 0
    for name in rest:
        while pos < len(optional) and optional[pos] != name:
            pos += 1
        if pos >= len(optional):
            return False
        pos += 1
    return True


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


def _run_all(con, queries):
    rows = {}
    descriptions = {}
    for qname, sql in queries.items():
        cur = con.execute(sql)
        names = [d[0] for d in cur.description]
        descriptions[qname] = names
        rows[qname] = [dict(zip(names, r)) for r in cur.fetchall()]
    return rows, descriptions


def test_build_catalog_from_duckdb_introspection(con):
    d = dialect_core.BaseDialect()
    queries = d.introspection_queries(["CORE"])
    assert isinstance(queries, dict)
    for name in SIX:
        assert name in queries, name

    rows, descriptions = _run_all(con, queries)

    for qname, names in descriptions.items():
        assert qname in REQUIRED_COLUMNS, qname
        assert _columns_match(qname, names), (qname, names)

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

    pk = field(customers, "primary_key")
    assert pk is not None
    assert list(field(pk, "columns")) == ["id"]
    uks = field(customers, "unique_keys")
    assert len(uks) == 1
    assert list(field(uks[0], "columns")) == ["email"]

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

    for uid, node in nodes.items():
        assert list(field(node, "indexes")) == [], uid


def test_introspection_queries_with_database_prefix():
    d = dialect_core.BaseDialect()
    queries = d.introspection_queries(["core"], "wh")
    assert isinstance(queries, dict)
    for name in SIX:
        assert name in queries, name
    for name in queries:
        assert name in SIX or name in OPTIONAL_QUERIES, name
    for qname, sql in queries.items():
        lowered = sql.lower()
        positions = [m.start() for m in re.finditer("information_schema", lowered)]
        for pos in positions:
            assert lowered[max(0, pos - 3):pos] == "wh.", (qname, sql)
    for name in SIX:
        assert "information_schema" in queries[name].lower(), name