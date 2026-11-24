# hotdocs-criterion: sha256:c4867d81ad4b242479f4f21770612c89ff7319199a9b056d74955d3b462266ee
import dialect_bigquery


def _messages(result):
    assert isinstance(result, list), "validate_physical must return a list, got %r" % (result,)
    for m in result:
        assert isinstance(m, str), "each message must be a string, got %r" % (m,)
    return result


def test_ac_bq_013_partition_expiration_days_bool_rejected():
    d = dialect_bigquery.dialect()
    msgs = _messages(d.validate_physical({"partition_expiration_days": True}))
    assert len(msgs) == 1, msgs
    assert msgs[0].startswith("partition_expiration_days must be"), msgs


def test_ac_bq_013_partition_expiration_days_zero_rejected():
    d = dialect_bigquery.dialect()
    msgs = _messages(d.validate_physical({"partition_expiration_days": 0}))
    assert len(msgs) == 1, msgs
    assert msgs[0].startswith("partition_expiration_days must be"), msgs


def test_ac_bq_013_partition_expiration_days_positive_accepted():
    d = dialect_bigquery.dialect()
    msgs = _messages(d.validate_physical({"partition_expiration_days": 7}))
    assert msgs == []