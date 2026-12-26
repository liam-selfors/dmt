# hotdocs-criterion: sha256:b57665af172ba8cd9874a50688bf5ac669dc8a8e45ef9a4e8f727e637c5101e5
"""AC-DCORE-004: sql_string wraps a value in single quotes, doubling every single quote."""

import dialect_core


def test_sql_string_plain_value():
    assert dialect_core.sql_string("abc") == "'abc'"


def test_sql_string_doubles_single_quote():
    assert dialect_core.sql_string("O'Brien") == "'O''Brien'"


def test_sql_string_both_values():
    results = [dialect_core.sql_string(v) for v in ("abc", "O'Brien")]
    assert results == ["'abc'", "'O''Brien'"]