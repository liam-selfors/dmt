# hotdocs-criterion: sha256:62cf6d97717e937d443024a567f54a7b88c7037b47e1964035b8303d85c3c797
import dialect_core


def test_ac_dcore_004_sql_string_quotes_and_doubles_single_quotes():
    assert dialect_core.sql_string("abc") == "'abc'"
    assert dialect_core.sql_string("O'Brien") == "'O''Brien'"


def test_ac_dcore_004_sql_string_returns_str():
    result = dialect_core.sql_string("abc")
    assert isinstance(result, str)
    result2 = dialect_core.sql_string("O'Brien")
    assert isinstance(result2, str)