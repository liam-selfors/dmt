# hotdocs-criterion: sha256:0533c95c3d53187ffa021af25757667bb2aba77b2fa6fbcc177b3586523d89cd
"""AC-DUCK-006 — normalize_default strips parentheses and casts and
lower-cases the portable keywords (R-DUCK-007)."""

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
def test_normalize_default(duck, raw, expected):
    result = duck.normalize_default(raw)
    if expected is None:
        assert result is None
    else:
        assert result == expected


def test_normalize_default_all_results_in_order(duck):
    inputs = [raw for raw, _ in CASES]
    expected = [exp for _, exp in CASES]
    results = [duck.normalize_default(raw) for raw in inputs]
    assert results == expected