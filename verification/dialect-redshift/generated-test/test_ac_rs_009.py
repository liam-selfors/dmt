# hotdocs-criterion: sha256:dd035b444733b8c2eee8cd74b9610f8179c48bf5de8cf9c296b08ed4f1ca47a8
import dialect_redshift


def _messages(result):
    assert isinstance(result, list), "validate_physical must return a list"
    return [str(m) for m in result]


def test_ac_rs_009_sortkey_validation():
    d = dialect_redshift.dialect()

    invalid_cases = [
        {"sortkey": []},
        {"sortkey": "d"},
        {"sortkey": ["d", 1]},
    ]
    for options in invalid_cases:
        msgs = _messages(d.validate_physical(options))
        assert len(msgs) == 1, (options, msgs)
        assert msgs[0].startswith("sortkey must be"), (options, msgs)

    valid = d.validate_physical({"sortkey": ["d"]})
    assert list(valid) == []