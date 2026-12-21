# hotdocs-criterion: sha256:b1f25666cffd07c49699174b66fcfc0d95c1903d7562677e7ee5009dd094d9fc
"""AC-DCORE-004: sql_string wraps in single quotes and doubles embedded quotes."""

import dialect_core


def test_ac_dcore_004_sql_string_quotes_and_escapes():
    assert dialect_core.sql_string("abc") == "'abc'"
    assert dialect_core.sql_string("O'Brien") == "'O''Brien'"