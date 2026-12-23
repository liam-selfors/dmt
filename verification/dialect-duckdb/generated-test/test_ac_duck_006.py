# hotdocs-criterion: sha256:73ad55764ba9bf2b07246bb0e55887b74392cacfe7d6263cbad1b1796c78c981
"""AC-DUCK-006: DuckDB normalize_default strips wrapping parentheses (outside
string literals) and casts, and lower-cases the portable time keywords."""

import pytest

import dialect_duckdb


CASES = [
    ("CAST('x' AS VARCHAR)", "'x'"),
    ("'x'", "'x'"),
    ("0", "0"),
    ("CAST(-1.5 AS DECIMAL(2,1))", "-1.5"),
    ("now()", "current_timestamp"),
    ("CURRENT_TIMESTAMP", "current_timestamp"),
    ("current_date", "current_date"),
    ("true", "true"),
    (None, None),
    ("('a)b')", "'a)b'"),
    ("(1)::INTEGER", "1"),
    ("CAST((2) AS INTEGER)", "2"),
    ("'x'::VARCHAR", "'x'"),
    ("((0))", "0"),
    ("'it''s'", "'it''s'"),
]


@pytest.fixture(scope="module")
def duck():
    return dialect_duckdb.dialect()


@pytest.mark.parametrize("raw, expected", CASES, ids=[repr(c[0]) for c in CASES])
def test_normalize_default_each(duck, raw, expected):
    assert duck.normalize_default(raw) == expected


def test_normalize_default_all_results(duck):
    raws = [raw for raw, _ in CASES]
    expected = [exp for _, exp in CASES]
    results = [duck.normalize_default(raw) for raw in raws]
    assert results == expected