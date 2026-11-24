# hotdocs-criterion: sha256:af5f89d982f571b04897c10a065b0ce73054271641a8e31deeb9f8c5aa5d2f03
import pytest
import sqlglot
from sqlglot import exp

import dialect_bigquery


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


QUERY_NAMES = ["tables", "columns", "key_constraints", "foreign_keys", "checks", "indexes"]

CORE = "`my-proj`.core.INFORMATION_SCHEMA"
SALES = "`my-proj`.sales.INFORMATION_SCHEMA"


def _is_single_limit0_select(sql):
    text = sql.strip().rstrip(";").strip()
    if not text.endswith("LIMIT 0"):
        return False
    parsed = [s for s in sqlglot.parse(text, read="bigquery") if s is not None]
    return len(parsed) == 1 and isinstance(parsed[0], exp.Select)


@pytest.fixture
def queries():
    d = dialect_bigquery.dialect()
    return d.introspection_queries(["core", "sales"], database="my-proj")


def test_returns_all_six_queries(queries):
    for name in QUERY_NAMES:
        assert name in queries, name
        assert isinstance(queries[name], str)


def test_union_queries_read_both_datasets(queries):
    for name in ["tables", "columns", "key_constraints", "foreign_keys"]:
        sql = queries[name]
        assert CORE in sql, (name, sql)
        assert SALES in sql, (name, sql)
        assert "UNION ALL" in sql, (name, sql)
    # indexes: either a per-dataset UNION ALL, or (per R-BQ-005) a no-rows SELECT
    idx = queries["indexes"]
    if not _is_single_limit0_select(idx):
        assert CORE in idx and SALES in idx and "UNION ALL" in idx, idx


def test_specific_views(queries):
    assert "TABLE_OPTIONS" in queries["tables"]
    assert "COLUMN_FIELD_PATHS" in queries["columns"]
    assert "CONSTRAINT_COLUMN_USAGE" in queries["foreign_keys"]


def test_checks_is_single_select_with_limit_0(queries):
    sql = queries["checks"]
    text = sql.strip().rstrip(";").strip()
    assert text.endswith("LIMIT 0"), sql
    parsed = [s for s in sqlglot.parse(text, read="bigquery") if s is not None]
    assert len(parsed) == 1, sql
    assert isinstance(parsed[0], exp.Select), sql
    assert "UNION ALL" not in text.upper(), sql


def test_database_none_raises_value_error():
    d = dialect_bigquery.dialect()
    with pytest.raises(ValueError):
        d.introspection_queries(["core", "sales"], database=None)