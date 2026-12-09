# hotdocs-criterion: sha256:dfaef0c1d501dc3c8e6ebadbbef256356ebc7c23ac276cb85912087f365a3a05
"""AC-BQ-002: BigQuery render_type mapping and NUMERIC normalization round trip."""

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
def d():
    return dialect_bigquery.dialect()


@pytest.mark.parametrize("logical, expected", CASES)
def test_render_type(d, logical, expected):
    assert d.render_type(logical) == expected


def test_render_type_all_results_in_order(d):
    results = [d.render_type(t) for t, _ in CASES]
    assert results == [e for _, e in CASES]


def test_logical_type_of_normalized_numeric_with_space(d):
    normalized = d.normalize_physical("NUMERIC(10, 2)")
    assert d.logical_type(normalized) == "decimal(10,2)"