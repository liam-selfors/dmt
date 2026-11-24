# hotdocs-criterion: sha256:51fe07c29d819af81f93ab2f27d2ec3060d660b988e392f491166d323c57a029
"""AC-TSQL-008 (covers R-TSQL-007): normalize_default strips SQL Server's outer parentheses."""

import pytest

import dialect_tsql


@pytest.fixture
def d():
    return dialect_tsql.dialect()


@pytest.mark.parametrize(
    "raw, expected",
    [
        ("((0))", "0"),
        ("(N'x')", "'x'"),
        ("(getdate())", "current_timestamp"),
        ("((1))", "1"),
        (None, None),
    ],
)
def test_normalize_default_strips_sqlserver_parentheses(d, raw, expected):
    assert d.normalize_default(raw) == expected


def test_normalize_default_all_values_in_order(d):
    raws = ["((0))", "(N'x')", "(getdate())", "((1))", None]
    results = [d.normalize_default(r) for r in raws]
    assert results == ["0", "'x'", "current_timestamp", "1", None]


def test_normalize_default_none_is_none(d):
    assert d.normalize_default(None) is None