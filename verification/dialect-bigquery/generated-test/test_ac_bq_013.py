# hotdocs-criterion: sha256:37c11e7ca2db39050bb0ba447ff1693a83f7ac81ca6fd564da900794fe7c5a6b
import dialect_bigquery


def _messages(result):
    return list(result)


def test_ac_bq_013_partition_expiration_days_validation():
    d = dialect_bigquery.dialect()

    bool_msgs = _messages(d.validate_physical({"partition_expiration_days": True}))
    assert len(bool_msgs) == 1, bool_msgs
    assert isinstance(bool_msgs[0], str)
    assert bool_msgs[0].startswith("partition_expiration_days must be"), bool_msgs

    zero_msgs = _messages(d.validate_physical({"partition_expiration_days": 0}))
    assert len(zero_msgs) == 1, zero_msgs
    assert isinstance(zero_msgs[0], str)
    assert zero_msgs[0].startswith("partition_expiration_days must be"), zero_msgs

    ok_msgs = _messages(d.validate_physical({"partition_expiration_days": 7}))
    assert ok_msgs == [], ok_msgs