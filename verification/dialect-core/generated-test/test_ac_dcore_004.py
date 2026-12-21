# hotdocs-criterion: sha256:521d138d479e5033ef9ae6469620441bbb067f3bc130982e7d2fe4d4962c5c2f
"""AC-DCORE-004: sql_string wraps in single quotes and doubles embedded quotes.

Covers: R-DCORE-004
"""

import dialect_core


def test_sql_string_plain_value_is_wrapped_in_single_quotes():
    assert dialect_core.sql_string("abc") == "'abc'"


def test_sql_string_doubles_embedded_single_quote():
    assert dialect_core.sql_string("O'Brien") == "'O''Brien'"


def test_sql_string_on_each_given_string():
    results = [dialect_core.sql_string(v) for v in ("abc", "O'Brien")]
    assert results == ["'abc'", "'O''Brien'"]