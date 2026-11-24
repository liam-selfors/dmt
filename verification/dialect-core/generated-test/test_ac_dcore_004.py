# hotdocs-criterion: sha256:8f50dcc716ce90a244c1b695e45006ba9e4932f2405dd3f17f5cbe46a19e53b4
import dialect_core


def test_ac_dcore_004_sql_string_quotes_and_doubles_single_quotes():
    assert dialect_core.sql_string("abc") == "'abc'"
    assert dialect_core.sql_string("O'Brien") == "'O''Brien'"