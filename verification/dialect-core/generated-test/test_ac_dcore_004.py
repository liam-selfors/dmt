# hotdocs-criterion: sha256:0e4b81123892c7ff9fb0486ebf4103f96577b1f50a935564aa531e44943e1bcb
"""AC-DCORE-004: sql_string wraps a value in single quotes, doubling every single quote.

Covers: R-DCORE-004
"""

import dialect_core


def test_sql_string_plain_value_is_wrapped_in_single_quotes():
    assert dialect_core.sql_string("abc") == "'abc'"


def test_sql_string_doubles_embedded_single_quote():
    assert dialect_core.sql_string("O'Brien") == "'O''Brien'"


def test_sql_string_results_for_both_given_strings():
    results = [dialect_core.sql_string(v) for v in ("abc", "O'Brien")]
    assert results == ["'abc'", "'O''Brien'"]