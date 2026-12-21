# hotdocs-criterion: sha256:fa275f119d0c1be7df3eee138d5d949b71e31692bbdf89ef0ae3ebda445e53f2
"""AC-PG-009 (covers R-PG-008): PostgreSQL normalize_default round-trips the
defaults dmt renders back to the same text.

Given dialect()
When normalize_default is called with "'x'::character varying", "(0)::numeric",
"'-1.5'::numeric", "now()", "CURRENT_TIMESTAMP", "CURRENT_DATE", "true", None
Then the results are "'x'", "0", "-1.5", "current_timestamp",
"current_timestamp", "current_date", "true", None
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


@pytest.fixture
def pg():
    return dialect_postgres.dialect()


@pytest.mark.parametrize("raw,expected", CASES)
def test_ac_pg_009_normalize_default_each(pg, raw, expected):
    result = pg.normalize_default(raw)
    if expected is None:
        assert result is None
    else:
        assert result == expected


def test_ac_pg_009_normalize_default_all_in_order():
    d = dialect_postgres.dialect()
    raws = [raw for raw, _ in CASES]
    expected = [exp for _, exp in CASES]
    results = [d.normalize_default(raw) for raw in raws]
    assert results == expected