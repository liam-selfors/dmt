# hotdocs-criterion: sha256:f7702f6f3c4b71f69099e4e9f976d407b2a655cdc5a2430ab4f90a309ee3aa45
import dialect_core


def test_sql_string_wraps_in_single_quotes():
    assert dialect_core.sql_string("abc") == "'abc'"


def test_sql_string_doubles_embedded_single_quote():
    assert dialect_core.sql_string("O'Brien") == "'O''Brien'"


def test_sql_string_both_given_strings():
    results = [dialect_core.sql_string(v) for v in ("abc", "O'Brien")]
    assert results == ["'abc'", "'O''Brien'"]