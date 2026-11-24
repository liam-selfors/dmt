# hotdocs-criterion: sha256:7426b47e84b3627a2fa5e93477eae74d0f1e95b3135edb9c01582dbbc2b9632d
"""AC-SNOW-010 (covers R-SNOW-004): validate_physical accepts the boolean
options and returns exactly one message naming the option for each wrong
boolean value."""

import pytest

import dialect_snowflake


def _messages(result):
    assert result is not None
    msgs = list(result)
    return [m if isinstance(m, str) else str(m) for m in msgs]


@pytest.fixture
def d():
    return dialect_snowflake.dialect()


def test_valid_boolean_options_give_no_messages(d):
    result = d.validate_physical(
        {"transient": True, "change_tracking": False, "rely_constraints": True}
    )
    assert _messages(result) == []


@pytest.mark.parametrize(
    "options, key",
    [
        ({"transient": "yes"}, "transient"),
        ({"change_tracking": 1}, "change_tracking"),
        ({"rely_constraints": "no"}, "rely_constraints"),
    ],
)
def test_wrong_boolean_value_gives_one_message_naming_option(d, options, key):
    msgs = _messages(d.validate_physical(options))
    assert len(msgs) == 1, msgs
    assert key in msgs[0], msgs
    assert "unknown physical option" not in msgs[0], msgs