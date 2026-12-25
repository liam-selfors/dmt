# hotdocs-criterion: sha256:eaa570bac048d4aec9671d4ff8f13e36c93c7be7ba1db9966dd49eed07b29b3a
"""AC-DCORE-004: sql_string wraps a value in single quotes, doubling every single quote."""

import dialect_core


def test_sql_string_plain_value():
    assert dialect_core.sql_string("abc") == "'abc'"


def test_sql_string_doubles_embedded_single_quote():
    assert dialect_core.sql_string("O'Brien") == "'O''Brien'"


def test_sql_string_both_values_together():
    results = [dialect_core.sql_string(v) for v in ("abc", "O'Brien")]
    assert results == ["'abc'", "'O''Brien'"]