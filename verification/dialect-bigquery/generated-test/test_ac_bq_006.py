# hotdocs-criterion: sha256:ab420037b6ad19cbc0ff124d97d4ba99b33d73d1bfceb2c78c48e1cfdcb40a4f
"""AC-BQ-006: BigQuery introspection queries (covers R-BQ-005)."""

import pytest
import sqlglot
from sqlglot import exp

import dialect_bigquery


SCHEMAS = ["core", "sales"]
CORE_REF = "`my-proj`.core.INFORMATION_SCHEMA"
SALES_REF = "`my-proj`.sales.INFORMATION_SCHEMA"
QUERY_NAMES = ["tables", "columns", "key_constraints", "foreign_keys", "checks", "indexes"]


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _queries():
    d = dialect_bigquery.dialect()
    return d.introspection_queries(["core", "sales"], database="my-proj")


def _is_single_limit0_select(sql):
    parsed = [s for s in sqlglot.parse(sql, read="bigquery") if s is not None]
    return (
        len(parsed) == 1
        and isinstance(parsed[0], exp.Select)
        and sql.rstrip().rstrip(";").rstrip().endswith("LIMIT 0")
    )


def test_returns_all_six_queries():
    queries = _queries()
    for name in QUERY_NAMES:
        sql = field(queries, name)
        assert isinstance(sql, str) and sql.strip(), name


@pytest.mark.parametrize("name", ["tables", "columns", "key_constraints", "foreign_keys"])
def test_query_unions_every_dataset(name):
    sql = field(_queries(), name)
    assert CORE_REF in sql, sql
    assert SALES_REF in sql, sql
    assert "UNION ALL" in sql.upper(), sql
    # the dataset parts are joined by UNION ALL
    first, second = sorted([sql.index(CORE_REF), sql.index(SALES_REF)])
    assert "UNION ALL" in sql[first:second].upper(), sql


def test_indexes_query_is_union_or_empty_select():
    # R-BQ-005 makes indexes a no-row SELECT ending with LIMIT 0; the
    # criterion's "every query except checks" wording would make it a
    # per-dataset UNION ALL. Accept either documented shape.
    sql = field(_queries(), "indexes")
    unioned = CORE_REF in sql and SALES_REF in sql and "UNION ALL" in sql.upper()
    assert unioned or _is_single_limit0_select(sql), sql


def test_tables_reads_table_options():
    sql = field(_queries(), "tables")
    assert "TABLE_OPTIONS" in sql, sql


def test_columns_reads_column_field_paths():
    sql = field(_queries(), "columns")
    assert "COLUMN_FIELD_PATHS" in sql, sql


def test_foreign_keys_reads_constraint_column_usage():
    sql = field(_queries(), "foreign_keys")
    assert "CONSTRAINT_COLUMN_USAGE" in sql, sql


def test_checks_is_one_select_ending_with_limit_0():
    sql = field(_queries(), "checks")
    parsed = [s for s in sqlglot.parse(sql, read="bigquery") if s is not None]
    assert len(parsed) == 1, sql
    assert isinstance(parsed[0], exp.Select), sql
    assert sql.rstrip().endswith("LIMIT 0"), sql


def test_database_none_raises_value_error():
    d = dialect_bigquery.dialect()
    with pytest.raises(ValueError):
        d.introspection_queries(["core", "sales"], database=None)