# hotdocs-criterion: sha256:b6c4018f187eb3449bd06bc8aefb69d38e1c5fc3ff3c75752f337854d960a699
import re

import duckdb
import pytest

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

SETUP_STATEMENTS = [
    "CREATE SCHEMA core",
    "CREATE SCHEMA other",
    "CREATE TABLE core.customers (id INTEGER NOT NULL PRIMARY KEY, email VARCHAR UNIQUE)",
    "CREATE TABLE core.orders (id INTEGER NOT NULL PRIMARY KEY, "
    "customer_id INTEGER REFERENCES core.customers (id), "
    "amount DECIMAL(10,2) DEFAULT 0 NOT NULL CHECK (amount >= 0))",
    "CREATE TABLE other.junk (x INTEGER)",
]

CUSTOMERS = "table.core.customers"
ORDERS = "table.core.orders"


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


@pytest.fixture
def con():
    connection = duckdb.connect(":memory:")
    for statement in SETUP_STATEMENTS:
        connection.execute(statement)
    try:
        yield connection
    finally:
        connection.close()


@pytest.fixture
def introspected(con):
    d = dialect_core.BaseDialect()
    queries = d.introspection_queries(["CORE"])
    names_by_query = {}
    rows_by_query = {}
    for query_name, sql in queries.items():
        cur = con.execute(sql)
        names = [desc[0] for desc in cur.description]
        names_by_query[query_name] = names
        rows_by_query[query_name] = [dict(zip(names, row)) for row in cur.fetchall()]
    catalog = d.build_catalog(rows_by_query)
    return names_by_query, catalog


def _nodes(catalog):
    return field(catalog, "nodes")


def test_each_query_has_exactly_the_documented_column_names_in_order(introspected):
    names_by_query, _ = introspected
    assert set(names_by_query) == set(EXPECTED_COLUMNS)
    for query_name, expected in EXPECTED_COLUMNS.items():
        assert names_by_query[query_name] == expected, query_name


def test_nodes_are_exactly_the_two_core_tables_with_empty_descriptions(introspected):
    _, catalog = introspected
    nodes = _nodes(catalog)
    assert set(nodes.keys()) == {CUSTOMERS, ORDERS}
    for unique_id in (CUSTOMERS, ORDERS):
        assert field(nodes[unique_id], "description") == ""


def test_orders_columns(introspected):
    _, catalog = introspected
    columns = list(field(_nodes(catalog)[ORDERS], "columns"))
    assert [field(c, "name") for c in columns] == ["id", "customer_id", "amount"]
    assert [field(c, "type") for c in columns] == ["integer", "integer", "decimal(10,2)"]
    assert [field(c, "nullable") for c in columns] == [False, True, False]
    assert [field(c, "default") for c in columns] == [None, None, "0"]
    assert [field(c, "description") for c in columns] == ["", "", ""]


def test_customers_keys(introspected):
    _, catalog = introspected
    customers = _nodes(catalog)[CUSTOMERS]
    primary_key = field(customers, "primary_key")
    assert primary_key is not None
    assert list(field(primary_key, "columns")) == ["id"]
    unique_keys = list(field(customers, "unique_keys"))
    assert len(unique_keys) == 1
    assert list(field(unique_keys[0], "columns")) == ["email"]


def test_orders_primary_key_and_foreign_key(introspected):
    _, catalog = introspected
    orders = _nodes(catalog)[ORDERS]
    primary_key = field(orders, "primary_key")
    assert primary_key is not None
    assert list(field(primary_key, "columns")) == ["id"]
    foreign_keys = list(field(orders, "foreign_keys"))
    assert len(foreign_keys) == 1
    fk = foreign_keys[0]
    assert list(field(fk, "columns")) == ["customer_id"]
    assert field(fk, "ref_unique_id") == CUSTOMERS
    assert list(field(fk, "referenced_columns")) == ["id"]
    assert field(fk, "on_delete") == "no_action"
    assert field(fk, "on_update") == "no_action"


def test_orders_check_expression_and_no_indexes(introspected):
    _, catalog = introspected
    nodes = _nodes(catalog)
    checks = list(field(nodes[ORDERS], "checks"))
    expressions = [field(c, "expression") for c in checks]
    assert any("amount >= 0" in (e or "") for e in expressions), expressions
    for unique_id in (CUSTOMERS, ORDERS):
        assert list(field(nodes[unique_id], "indexes")) == []


def test_introspection_queries_with_database_prefix_information_schema():
    d = dialect_core.BaseDialect()
    queries = d.introspection_queries(["core"], "wh")
    assert set(queries.keys()) == set(EXPECTED_COLUMNS)
    total = 0
    for query_name, sql in queries.items():
        for match in re.finditer("information_schema", sql, flags=re.IGNORECASE):
            total += 1
            start = match.start()
            assert sql[max(0, start - 3):start] == "wh.", (query_name, sql)
    assert total >= 1