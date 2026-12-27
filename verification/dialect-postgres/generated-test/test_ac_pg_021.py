# hotdocs-criterion: sha256:0a0d62816dc9ad4c54726bed6d6754567ee97cb96ddb0c93f56e15c7ecbbe813
"""AC-PG-021 (covers R-PG-008): normalize_default strips trailing casts,
including schema-qualified, double-quoted and array type names, but leaves
casts inside string literals and function calls alone."""

import pytest

import dialect_postgres


CASES = [
    ("'new'::shop.order_status", "'new'"),
    ("'x'::shop.\"Mood\"", "'x'"),
    ("'x'::\"Mood\"", "'x'"),
    ("'x'::\"My Schema\".\"Odd.Name\"", "'x'"),
    ("'{ok}'::shop.mood[]", "'{ok}'"),
    ("'{}'::text[]", "'{}'"),
    ("'it''s'::shop.mood", "'it''s'"),
    ("'a::b.c'", "'a::b.c'"),
    (
        "nextval('shop.t_id_seq'::regclass)",
        "nextval('shop.t_id_seq'::regclass)",
    ),
]


@pytest.fixture(scope="module")
def d():
    return dialect_postgres.dialect()


@pytest.mark.parametrize("raw,expected", CASES, ids=[c[0] for c in CASES])
def test_ac_pg_021_normalize_default(d, raw, expected):
    assert d.normalize_default(raw) == expected