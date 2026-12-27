# hotdocs-criterion: sha256:8a6095c188143f0c110b224c5fca6e4d22a82321b19552ffafd573f731233d9f
"""AC-DCORE-004: sql_string wraps a value in single quotes, doubling every single quote."""

import dialect_core


def test_sql_string_plain_value():
    assert dialect_core.sql_string("abc") == "'abc'"


def test_sql_string_doubles_single_quote():
    assert dialect_core.sql_string("O'Brien") == "'O''Brien'"


def test_sql_string_both_values():
    results = [dialect_core.sql_string(v) for v in ("abc", "O'Brien")]
    assert results == ["'abc'", "'O''Brien'"]