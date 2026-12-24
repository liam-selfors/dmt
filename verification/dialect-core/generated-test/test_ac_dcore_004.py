# hotdocs-criterion: sha256:dc0a084346b47e7aba1b17d28247eeb0206c59b49e35fba697e52e0a001ddb17
import dialect_core


def test_sql_string_plain():
    assert dialect_core.sql_string("abc") == "'abc'"


def test_sql_string_doubles_single_quote():
    assert dialect_core.sql_string("O'Brien") == "'O''Brien'"


def test_sql_string_both_results():
    results = [dialect_core.sql_string(v) for v in ("abc", "O'Brien")]
    assert results == ["'abc'", "'O''Brien'"]