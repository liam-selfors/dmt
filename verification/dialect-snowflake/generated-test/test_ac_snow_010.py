# hotdocs-criterion: sha256:047560b71c31fb8584922e8477778d703a291938779d9937843a16253c0b4b3b
"""AC-SNOW-010: validate_physical accepts boolean options and rejects non-boolean values.

Covers: R-SNOW-004
"""

import dialect_snowflake


def _messages(result):
    assert result is not None
    messages = list(result)
    for message in messages:
        assert isinstance(message, str)
    return messages


def test_valid_boolean_options_give_no_messages():
    d = dialect_snowflake.dialect()
    result = d.validate_physical(
        {"transient": True, "change_tracking": False, "rely_constraints": True}
    )
    assert _messages(result) == []


def test_transient_non_boolean_gives_one_message_naming_option():
    d = dialect_snowflake.dialect()
    messages = _messages(d.validate_physical({"transient": "yes"}))
    assert len(messages) == 1, messages
    assert "transient" in messages[0], messages


def test_change_tracking_non_boolean_gives_one_message_naming_option():
    d = dialect_snowflake.dialect()
    messages = _messages(d.validate_physical({"change_tracking": 1}))
    assert len(messages) == 1, messages
    assert "change_tracking" in messages[0], messages


def test_rely_constraints_non_boolean_gives_one_message_naming_option():
    d = dialect_snowflake.dialect()
    messages = _messages(d.validate_physical({"rely_constraints": "no"}))
    assert len(messages) == 1, messages
    assert "rely_constraints" in messages[0], messages


def test_wrong_value_messages_are_not_unknown_option_messages():
    d = dialect_snowflake.dialect()
    for options, key in (
        ({"transient": "yes"}, "transient"),
        ({"change_tracking": 1}, "change_tracking"),
        ({"rely_constraints": "no"}, "rely_constraints"),
    ):
        messages = _messages(d.validate_physical(options))
        assert len(messages) == 1, messages
        assert key in messages[0], messages
        assert "unknown physical option" not in messages[0], messages