# hotdocs-criterion: sha256:2f489680be214e1e0a1d5d2ba13e274ac1a18d5cc9b67b8fc0cdfd0120bd0cfb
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


@pytest.fixture
def d():
    return dialect_postgres.dialect()


@pytest.mark.parametrize("raw,expected", CASES)
def test_normalize_default_maps_text(d, raw, expected):
    assert d.normalize_default(raw) == expected


def test_normalize_default_none_returns_none(d):
    assert d.normalize_default(None) is None