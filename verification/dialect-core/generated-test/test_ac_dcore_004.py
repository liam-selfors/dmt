# hotdocs-criterion: sha256:5c9c0683ba2aaab95bee0763115290e70711b309a28fc15b0bc37a1a1a4f2a02
"""AC-DCORE-004: sql_string wraps a value in single quotes, doubling every single quote.

Covers: R-DCORE-004

Given the strings "abc" and "O'Brien"
When sql_string is called on each
Then the results are "'abc'" and "'O''Brien'"
"""

import dialect_core


def test_sql_string_wraps_plain_string_in_single_quotes():
    result = dialect_core.sql_string("abc")
    assert isinstance(result, str)
    assert result == "'abc'"


def test_sql_string_doubles_embedded_single_quote():
    result = dialect_core.sql_string("O'Brien")
    assert isinstance(result, str)
    assert result == "'O''Brien'"


def test_ac_dcore_004_both_strings():
    values = ["abc", "O'Brien"]
    results = [dialect_core.sql_string(v) for v in values]
    assert results == ["'abc'", "'O''Brien'"]