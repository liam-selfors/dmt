# hotdocs-criterion: sha256:211a0bb6059e58cd82b1b91c279f00862e41fd89141271d18311644a5c41db52
import re

import pytest

import dialect_snowflake


EXPECTED_NAMES = {"tables", "columns", "key_constraints", "foreign_keys", "checks", "indexes"}


def _queries():
    d = dialect_snowflake.dialect()
    return d.introspection_queries(["core", "Sales"], database="DW")


def test_returns_six_query_names():
    queries = _queries()
    assert isinstance(queries, dict)
    assert set(queries.keys()) == EXPECTED_NAMES
    for name in EXPECTED_NAMES:
        assert isinstance(queries[name], str)


def test_key_constraints_uses_show_keys_and_pipe():
    sql = _queries()["key_constraints"]
    assert "SHOW PRIMARY KEYS IN DATABASE DW" in sql
    assert "SHOW UNIQUE KEYS IN DATABASE DW" in sql
    assert "->>" in sql


def test_foreign_keys_uses_show_imported_keys():
    sql = _queries()["foreign_keys"]
    assert "SHOW IMPORTED KEYS IN DATABASE DW" in sql


def test_columns_references_information_schema_and_filters_case_insensitively():
    sql = _queries()["columns"]
    assert "DW.INFORMATION_SCHEMA.COLUMNS" in sql.upper()
    lowered = sql.lower()
    assert "'core'" in lowered
    assert "'sales'" in lowered
    assert re.search(r"\b(upper|lower)\s*\(", lowered) is not None


def test_database_none_raises_value_error():
    d = dialect_snowflake.dialect()
    with pytest.raises(ValueError):
        d.introspection_queries(["core", "Sales"], database=None)