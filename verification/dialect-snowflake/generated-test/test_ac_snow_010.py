# hotdocs-criterion: sha256:115ecc7884ba91a5f5edca2a22abba450f7f93e504562f9ed88b97bfbc616ce4
"""AC-SNOW-010: validate_physical accepts valid boolean options and rejects
non-boolean values with exactly one message naming the option.

Covers: R-SNOW-004
"""

import pytest

import dialect_snowflake


def test_valid_boolean_options_give_no_messages():
    d = dialect_snowflake.dialect()
    result = d.validate_physical(
        {"transient": True, "change_tracking": False, "rely_constraints": True}
    )
    assert list(result) == []


@pytest.mark.parametrize(
    "options, option_name",
    [
        ({"transient": "yes"}, "transient"),
        ({"change_tracking": 1}, "change_tracking"),
        ({"rely_constraints": "no"}, "rely_constraints"),
    ],
)
def test_wrong_value_gives_exactly_one_message_naming_option(options, option_name):
    d = dialect_snowflake.dialect()
    result = list(d.validate_physical(options))
    assert len(result) == 1, result
    message = result[0]
    assert isinstance(message, str), message
    assert option_name in message, message