# hotdocs-criterion: sha256:770dafdae5ea7e75164bc3f40fe9ebeef7a0750f54ec077b551ce92ec1ad402c
import dialect_core


def test_sql_string_plain_value_is_wrapped_in_single_quotes():
    assert dialect_core.sql_string("abc") == "'abc'"


def test_sql_string_doubles_embedded_single_quote():
    assert dialect_core.sql_string("O'Brien") == "'O''Brien'"


def test_sql_string_on_each_given_string():
    results = [dialect_core.sql_string(v) for v in ("abc", "O'Brien")]
    assert results == ["'abc'", "'O''Brien'"]