# hotdocs-criterion: sha256:2d366f5bd1668a0f8e95382cee4ff5ee5a4f4544618d145d80988c0bd9cc0599
"""AC-TSQL-008: normalize_default strips SQL Server's outer parentheses (R-TSQL-007)."""

import pytest

import dialect_tsql


@pytest.fixture
def d():
    return dialect_tsql.dialect()


def test_ac_tsql_008_normalize_default_all_cases(d):
    results = [
        d.normalize_default("((0))"),
        d.normalize_default("(N'x')"),
        d.normalize_default("(getdate())"),
        d.normalize_default("((1))"),
        d.normalize_default(None),
    ]
    assert results == ["0", "'x'", "current_timestamp", "1", None]


@pytest.mark.parametrize(
    "raw, expected",
    [
        ("((0))", "0"),
        ("(N'x')", "'x'"),
        ("(getdate())", "current_timestamp"),
        ("((1))", "1"),
    ],
)
def test_ac_tsql_008_normalize_default_each(d, raw, expected):
    assert d.normalize_default(raw) == expected


def test_ac_tsql_008_normalize_default_none(d):
    assert d.normalize_default(None) is None