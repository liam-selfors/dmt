# hotdocs-criterion: sha256:af36fc4d4507fea425dcfe015abe76b90d4f31c4906c6863208a0a8509375a78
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
def d():
    return dialect_postgres.dialect()


@pytest.mark.parametrize("raw,expected", CASES)
def test_normalize_default_each(d, raw, expected):
    assert d.normalize_default(raw) == expected


def test_normalize_default_all_results(d):
    results = [d.normalize_default(raw) for raw, _ in CASES]
    assert results == [expected for _, expected in CASES]