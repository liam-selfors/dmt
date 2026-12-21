# hotdocs-criterion: sha256:23fc1a0a7af720dbb9bf6f4d41be1738915c5cf4b97a5e8365f29344a412bee0
import pytest

import dialect_postgres


CASES = [
    ("((0))", "0"),
    ("('x'::text)::character varying", "'x'"),
    ("((1 + 2) * (3 + 4))", "(1 + 2) * (3 + 4)"),
    ("(1 + 2) * (3 + 4)", "(1 + 2) * (3 + 4)"),
    ("('a)' || 'b')", "'a)' || 'b'"),
    ("('(a' || 'b')", "'(a' || 'b'"),
    ("(1", "(1"),
    ("nextval('s'::regclass)", "nextval('s'::regclass)"),
    ("'5'::text", "'5'"),
    ("(now())", "current_timestamp"),
    ("CURRENT_DATE", "current_date"),
]


@pytest.fixture(scope="module")
def d():
    return dialect_postgres.dialect()


@pytest.mark.parametrize("raw,expected", CASES, ids=[c[0] for c in CASES])
def test_ac_pg_014_normalize_default(d, raw, expected):
    assert d.normalize_default(raw) == expected


def test_ac_pg_014_normalize_default_none(d):
    assert d.normalize_default(None) is None