# hotdocs-criterion: sha256:c1541b25c47655b2363cb908bacd6f1d47f458d6eaf4d156b90ff9fcc564bcb6
"""AC-BQ-006: BigQuery introspection queries span datasets with UNION ALL and require a database."""

import pytest

import dialect_bigquery


QUERY_NAMES = {"tables", "columns", "key_constraints", "foreign_keys", "checks", "indexes"}


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _queries():
    d = dialect_bigquery.dialect()
    return d.introspection_queries(["core", "sales"], database="my-proj")


def test_returns_the_six_catalog_queries():
    queries = _queries()
    assert isinstance(queries, dict)
    assert set(queries.keys()) == QUERY_NAMES
    for name, sql in queries.items():
        assert isinstance(sql, str), name
        assert sql.strip(), name


@pytest.mark.parametrize("name", ["tables", "columns", "key_constraints", "foreign_keys"])
def test_information_schema_queries_union_across_datasets(name):
    sql = _queries()[name]
    core = "`my-proj`.core.INFORMATION_SCHEMA"
    sales = "`my-proj`.sales.INFORMATION_SCHEMA"
    assert core in sql, sql
    assert sales in sql, sql
    assert "UNION ALL" in sql.upper(), sql
    parts = sql.upper().split("UNION ALL")
    assert len(parts) >= 2, sql
    upper_core = core.upper()
    upper_sales = sales.upper()
    assert any(upper_core in p and upper_sales not in p for p in parts), sql
    assert any(upper_sales in p and upper_core not in p for p in parts), sql


def test_tables_reads_table_options():
    sql = _queries()["tables"]
    assert "TABLE_OPTIONS" in sql.upper(), sql
    assert "INFORMATION_SCHEMA.TABLES" in sql.upper(), sql


def test_columns_reads_column_field_paths():
    sql = _queries()["columns"]
    assert "COLUMN_FIELD_PATHS" in sql.upper(), sql
    assert "INFORMATION_SCHEMA.COLUMNS" in sql.upper(), sql


def test_foreign_keys_reads_constraint_column_usage():
    sql = _queries()["foreign_keys"]
    assert "CONSTRAINT_COLUMN_USAGE" in sql.upper(), sql


def test_checks_is_one_select_ending_with_limit_0():
    sqlglot = pytest.importorskip("sqlglot")
    from sqlglot import exp

    sql = _queries()["checks"]
    assert sql.rstrip().endswith("LIMIT 0"), sql
    assert "INFORMATION_SCHEMA" not in sql.upper(), sql
    assert "UNION" not in sql.upper(), sql
    statements = [s for s in sqlglot.parse(sql, read="bigquery") if s is not None]
    assert len(statements) == 1, sql
    assert isinstance(statements[0], exp.Select), sql


def test_database_none_raises_value_error():
    d = dialect_bigquery.dialect()
    with pytest.raises(ValueError):
        d.introspection_queries(["core", "sales"], database=None)