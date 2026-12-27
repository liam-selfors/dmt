# hotdocs-criterion: sha256:4501fa2f8d04de07775a061d9ab84ca774181eb417f9a66999c5f920d4365502
import re

import duckdb
import pytest

import dialect_core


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
    "views": ["table_schema", "table_name", "kind"],
}

OPTIONAL_COLUMNS = {
    "tables": [],
    "columns": ["enum_labels", "generated"],
    "key_constraints": [],
    "foreign_keys": ["is_validated"],
    "checks": ["is_validated", "columns"],
    "indexes": ["method", "opclass", "unmodelled"],
    "extensions": [],
    "opclasses": [],
    "schemas": [],
    "views": [],
}


def _is_ordered_subset(items, allowed):
    pos = 0
    for item in items:
        while pos < len(allowed) and allowed[pos] != item:
            pos += 1
        if pos >= len(allowed):
            return False
        pos += 1
    return True


def _assert_columns_match(query_name, names):
    assert query_name in REQUIRED_COLUMNS, query_name
    required = REQUIRED_COLUMNS[query_name]
    assert names[:len(required)] == required, (query_name, names)
    rest = names[len(required):]
    assert _is_ordered_subset(rest, OPTIONAL_COLUMNS[query_name]), (query_name, names)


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


def test_ac_dcore_013_introspect_duckdb_catalog(con):
    d = dialect_core.BaseDialect()
    queries = d.introspection_queries(["CORE"])
    for name in SIX:
        assert name in queries, name

    rows = {}
    for name, sql in queries.items():
        cur = con.execute(sql)
        names = [desc[0] for desc in cur.description]
        _assert_columns_match(name, names)
        rows[name] = [dict(zip(names, r)) for r in cur.fetchall()]

    catalog = d.build_catalog(rows)
    nodes = field(catalog, "nodes")
    assert sorted(nodes.keys()) == ["table.core.customers", "table.core.orders"]
    for uid in nodes:
        assert field(nodes[uid], "description") == ""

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

    for uid in nodes:
        assert list(field(nodes[uid], "indexes")) == [], uid


def test_ac_dcore_013_queries_with_database_prefix():
    d = dialect_core.BaseDialect()
    queries = d.introspection_queries(["core"], "wh")
    for name in SIX:
        assert name in queries, name
    for name in queries:
        assert name in REQUIRED_COLUMNS, name

    total = 0
    for name, sql in queries.items():
        for m in re.finditer(r"information_schema", sql, re.IGNORECASE):
            total += 1
            i = m.start()
            assert sql[max(0, i - 3):i] == "wh.", (name, sql)
    assert total > 0