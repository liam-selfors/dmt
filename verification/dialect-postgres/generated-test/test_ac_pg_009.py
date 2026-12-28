# hotdocs-criterion: sha256:3ab18fb5d4dfebd15df25d8ec4eac49cb2005b5819e3cf110a34294b448192eb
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


@pytest.mark.parametrize("raw,expected", CASES)
def test_ac_pg_009_normalize_default(raw, expected):
    d = dialect_postgres.dialect()
    assert d.normalize_default(raw) == expected


def test_ac_pg_009_all_results_in_order():
    d = dialect_postgres.dialect()
    results = [d.normalize_default(raw) for raw, _ in CASES]
    assert results == [expected for _, expected in CASES]