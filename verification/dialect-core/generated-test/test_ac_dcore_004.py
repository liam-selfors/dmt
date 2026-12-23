# hotdocs-criterion: sha256:e00f8a5003db9635303d6619e2fa29e8e8e43e7addd24b38deebd0f9ad728c98
"""AC-DCORE-004: sql_string wraps in single quotes and doubles embedded single quotes."""

import dialect_core


def test_ac_dcore_004_sql_string_quotes_and_escapes():
    # Given the strings "abc" and "O'Brien"
    plain = "abc"
    with_quote = "O'Brien"

    # When sql_string is called on each
    result_plain = dialect_core.sql_string(plain)
    result_quote = dialect_core.sql_string(with_quote)

    # Then the results are "'abc'" and "'O''Brien'"
    assert result_plain == "'abc'"
    assert result_quote == "'O''Brien'"