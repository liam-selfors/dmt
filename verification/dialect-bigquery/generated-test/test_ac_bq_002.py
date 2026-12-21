# hotdocs-criterion: sha256:bcffb1c9666ac761a0e3cac17f1fc67585eef78180e47a9fef3924b062556887
"""AC-BQ-002: BigQuery render_type mapping and NUMERIC round trip (R-BQ-002)."""

import pytest

import dialect_bigquery


CASES = [
    ("integer", "INT64"),
    ("decimal(10,2)", "NUMERIC(10,2)"),
    ("decimal(40,10)", "BIGNUMERIC(40,10)"),
    ("decimal(20,12)", "BIGNUMERIC(20,12)"),
    ("timestamp", "DATETIME"),
    ("timestamp_tz", "TIMESTAMP"),
    ("uuid", "STRING(36)"),
    ("array<string(5)>", "ARRAY<STRING(5)>"),
    ("struct<a:integer,b:boolean>", "STRUCT<a INT64, b BOOL>"),
]


@pytest.fixture
def bq():
    return dialect_bigquery.dialect()


@pytest.mark.parametrize("logical, physical", CASES)
def test_render_type(bq, logical, physical):
    assert bq.render_type(logical) == physical


def test_render_type_all_results(bq):
    results = [bq.render_type(t) for t, _ in CASES]
    assert results == [p for _, p in CASES]


def test_logical_type_of_normalized_numeric_with_space(bq):
    normalized = bq.normalize_physical("NUMERIC(10, 2)")
    result = bq.logical_type(normalized)
    assert isinstance(result, str)
    assert result.replace(" ", "") == "decimal(10,2)"