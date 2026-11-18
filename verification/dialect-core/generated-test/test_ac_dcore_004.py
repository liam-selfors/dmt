# hotdocs-criterion: sha256:85a090e8d22a6d6076bf00e195cc07866bd7cd193d2bf666083bc733bf437722
import dialect_core


def test_sql_string_plain_value_is_wrapped_in_single_quotes():
    assert dialect_core.sql_string("abc") == "'abc'"


def test_sql_string_doubles_embedded_single_quote():
    assert dialect_core.sql_string("O'Brien") == "'O''Brien'"


def test_sql_string_both_values_together():
    results = [dialect_core.sql_string(v) for v in ("abc", "O'Brien")]
    assert results == ["'abc'", "'O''Brien'"]