# hotdocs-criterion: sha256:b9909e61d408d3268f7e0de14dd9b2100a28fb52fc001167c8e108bb28e4bf90
"""AC-PG-009: normalize_default strips casts/parentheses and maps time keywords.

Covers: R-PG-008
"""

import pytest

import dialect_postgres


CASES = [
    ("'x'::character varying", "'x'"),
    ("(0)::numeric", "0"),
    ("'-1.5'::numeric", "-1.5"),
    ("now()", "current_timestamp"),
    ("CURRENT_TIMESTAMP", "current_timestamp"),
    ("CURRENT_DATE", "current_date"),
    ("true", "true"),
    (None, None),
]


@pytest.fixture(scope="module")
def pg():
    return dialect_postgres.dialect()


@pytest.mark.parametrize("raw,expected", CASES)
def test_normalize_default_each(pg, raw, expected):
    assert pg.normalize_default(raw) == expected


def test_normalize_default_all_in_order(pg):
    raws = [raw for raw, _ in CASES]
    expected = [exp for _, exp in CASES]
    results = [pg.normalize_default(raw) for raw in raws]
    assert results == expected