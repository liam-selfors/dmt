# hotdocs-criterion: sha256:5b38c584ae341666be07765e980a1ce8c7375b2cf2e69d309c518109d64fa02a
import dialect_core


def test_ac_dcore_004_sql_string_quotes_and_doubles_single_quotes():
    assert dialect_core.sql_string("abc") == "'abc'"
    assert dialect_core.sql_string("O'Brien") == "'O''Brien'"