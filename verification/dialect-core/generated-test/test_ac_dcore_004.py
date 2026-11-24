# hotdocs-criterion: sha256:fb0e0cdec18bc2882b81bd72fb85227165c6c288664968315ac612b73939a535
"""AC-DCORE-004: sql_string wraps in single quotes and doubles embedded quotes."""

import dialect_core


def test_sql_string_plain_value():
    assert dialect_core.sql_string("abc") == "'abc'"


def test_sql_string_doubles_single_quote():
    assert dialect_core.sql_string("O'Brien") == "'O''Brien'"


def test_sql_string_both_values_together():
    results = [dialect_core.sql_string(v) for v in ("abc", "O'Brien")]
    assert results == ["'abc'", "'O''Brien'"]