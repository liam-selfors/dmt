# hotdocs-criterion: sha256:3dcda0abe9312f26cd9a3400182dcf52cea6e9e474a5093978ee43f34683d94f
import dialect_core


def test_ac_dcore_004_sql_string_quotes_and_doubles_single_quotes():
    assert dialect_core.sql_string("abc") == "'abc'"
    assert dialect_core.sql_string("O'Brien") == "'O''Brien'"