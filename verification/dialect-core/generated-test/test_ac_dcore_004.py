# hotdocs-criterion: sha256:b6f3550b329eb35c20d0db9fdebd850b950e1e5fc656c6f031438508771d7576
"""AC-DCORE-004: sql_string wraps in single quotes and doubles embedded quotes.

Covers: R-DCORE-004
"""

import dialect_core


def test_ac_dcore_004_sql_string_quotes_and_escapes():
    assert dialect_core.sql_string("abc") == "'abc'"
    assert dialect_core.sql_string("O'Brien") == "'O''Brien'"