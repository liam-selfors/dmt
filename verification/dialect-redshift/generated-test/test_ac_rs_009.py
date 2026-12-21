# hotdocs-criterion: sha256:9c832b61f715e159814ebecbcfc67d07ece86ce1e2475c45d913c1f6a3612a5f
import dialect_redshift


def _messages(result):
    assert isinstance(result, list), "validate_physical must return a list, got %r" % (result,)
    return [str(m) for m in result]


def test_ac_rs_009_sortkey_validation():
    d = dialect_redshift.dialect()

    invalid_inputs = [
        {"sortkey": []},
        {"sortkey": "d"},
        {"sortkey": ["d", 1]},
    ]
    for options in invalid_inputs:
        msgs = _messages(d.validate_physical(options))
        assert len(msgs) == 1, "expected exactly one message for " + repr(options) + ", got " + repr(msgs)
        assert msgs[0].startswith("sortkey must be"), (
            "message for " + repr(options) + " does not start with 'sortkey must be': " + repr(msgs[0])
        )

    valid = d.validate_physical({"sortkey": ["d"]})
    assert list(valid) == [], "expected [] for a valid sortkey, got " + repr(valid)