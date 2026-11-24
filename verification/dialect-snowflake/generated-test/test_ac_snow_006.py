# hotdocs-criterion: sha256:b02dd51522b0078dc1c31469a3fd75f0d521a1398d8ab4f5db4b35c85c16a77c
import pytest

import dialect_snowflake


EXPECTED_QUERY_NAMES = {
    "tables",
    "columns",
    "key_constraints",
    "foreign_keys",
    "checks",
    "indexes",
}


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _as_mapping(queries):
    if isinstance(queries, dict):
        return queries
    return {name: getattr(queries, name) for name in EXPECTED_QUERY_NAMES}


def _query_names(queries):
    if isinstance(queries, dict):
        return set(queries.keys())
    return {n for n in EXPECTED_QUERY_NAMES if hasattr(queries, n)}


@pytest.fixture
def snow():
    return dialect_snowflake.dialect()


def test_introspection_queries_with_database(snow):
    queries = snow.introspection_queries(["core", "Sales"], database="DW")

    assert _query_names(queries) == EXPECTED_QUERY_NAMES
    q = _as_mapping(queries)
    for name in EXPECTED_QUERY_NAMES:
        assert isinstance(field(q, name), str)

    key_constraints = field(q, "key_constraints")
    assert "SHOW PRIMARY KEYS IN DATABASE DW" in key_constraints
    assert "SHOW UNIQUE KEYS IN DATABASE DW" in key_constraints
    assert "->>" in key_constraints

    foreign_keys = field(q, "foreign_keys")
    assert "SHOW IMPORTED KEYS IN DATABASE DW" in foreign_keys

    columns = field(q, "columns")
    columns_upper = columns.upper().replace('"', "")
    assert "DW.INFORMATION_SCHEMA.COLUMNS" in columns_upper

    columns_lower = columns.lower()
    assert "'core'" in columns_lower
    assert "'sales'" in columns_lower
    assert "upper(" in columns_lower or "lower(" in columns_lower


def test_introspection_queries_without_database_raises(snow):
    with pytest.raises(ValueError):
        snow.introspection_queries(["core", "Sales"], database=None)