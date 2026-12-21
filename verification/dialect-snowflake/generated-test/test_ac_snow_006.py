# hotdocs-criterion: sha256:05f4c2a311c69cbaff408e82dbe4cf594549978c2d015aa4cee3dd387afb2120
"""AC-SNOW-006: introspection_queries for Snowflake (covers R-SNOW-005)."""

import re

import pytest

import dialect_snowflake


EXPECTED_NAMES = {
    "tables",
    "columns",
    "key_constraints",
    "foreign_keys",
    "checks",
    "indexes",
}


def _queries():
    d = dialect_snowflake.dialect()
    return d, d.introspection_queries(["core", "Sales"], database="DW")


def test_returns_six_query_names():
    _, queries = _queries()
    assert isinstance(queries, dict)
    assert set(queries.keys()) == EXPECTED_NAMES
    for name in EXPECTED_NAMES:
        assert isinstance(queries[name], str)
        assert queries[name].strip()


def test_key_constraints_uses_show_keys_and_pipe():
    _, queries = _queries()
    sql = queries["key_constraints"]
    assert "SHOW PRIMARY KEYS IN DATABASE DW" in sql
    assert "SHOW UNIQUE KEYS IN DATABASE DW" in sql
    assert "->>" in sql


def test_foreign_keys_uses_show_imported_keys():
    _, queries = _queries()
    sql = queries["foreign_keys"]
    assert "SHOW IMPORTED KEYS IN DATABASE DW" in sql


def test_columns_query_over_database_information_schema_case_insensitive_filter():
    _, queries = _queries()
    sql = queries["columns"]
    assert "DW.INFORMATION_SCHEMA.COLUMNS" in sql.upper()
    lowered = sql.lower()
    assert "'core'" in lowered
    assert "'sales'" in lowered
    assert re.search(r"\b(upper|lower)\s*\(", lowered) is not None


def test_database_none_raises_value_error():
    d = dialect_snowflake.dialect()
    with pytest.raises(ValueError):
        d.introspection_queries(["core", "Sales"], database=None)