# hotdocs-criterion: sha256:9bbb3b740e2516cca66dbd0428c501142e38888b4b5a1a8f84bea54ca0937b8a
"""AC-RS-009: validate_physical checks the sortkey option (R-RS-004)."""

import pytest

import dialect_redshift


def _messages(result):
    assert isinstance(result, list), "validate_physical must return a list, got %r" % (result,)
    out = []
    for m in result:
        assert isinstance(m, str), "each message must be a string, got %r" % (m,)
        out.append(m)
    return out


@pytest.fixture
def d():
    return dialect_redshift.dialect()


@pytest.mark.parametrize(
    "options",
    [
        {"sortkey": []},
        {"sortkey": "d"},
        {"sortkey": ["d", 1]},
    ],
    ids=["empty-list", "bare-string", "non-string-member"],
)
def test_invalid_sortkey_gives_exactly_one_message(d, options):
    msgs = _messages(d.validate_physical(options))
    assert len(msgs) == 1, "expected exactly one message for %r, got %r" % (options, msgs)
    assert msgs[0].startswith("sortkey must be"), (
        "message for %r should start with 'sortkey must be', got %r" % (options, msgs[0])
    )


def test_valid_sortkey_gives_no_messages(d):
    msgs = _messages(d.validate_physical({"sortkey": ["d"]}))
    assert msgs == []