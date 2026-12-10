# hotdocs-criterion: sha256:86343907208f392163df9dbaa4ea45e3429e3c0da9cbb25c3a30a577dbe75bff
"""AC-BQ-013: validate_physical checks partition_expiration_days is a positive int.

Covers: R-BQ-004
"""

import dialect_bigquery


def _messages(result):
    return list(result)


def test_partition_expiration_days_bool_is_rejected():
    d = dialect_bigquery.dialect()
    msgs = _messages(d.validate_physical({"partition_expiration_days": True}))
    assert len(msgs) == 1, msgs
    assert isinstance(msgs[0], str)
    assert msgs[0].startswith("partition_expiration_days must be"), msgs


def test_partition_expiration_days_zero_is_rejected():
    d = dialect_bigquery.dialect()
    msgs = _messages(d.validate_physical({"partition_expiration_days": 0}))
    assert len(msgs) == 1, msgs
    assert isinstance(msgs[0], str)
    assert msgs[0].startswith("partition_expiration_days must be"), msgs


def test_partition_expiration_days_positive_int_is_accepted():
    d = dialect_bigquery.dialect()
    msgs = _messages(d.validate_physical({"partition_expiration_days": 7}))
    assert msgs == [], msgs


def test_each_value_in_turn_on_same_dialect():
    d = dialect_bigquery.dialect()
    bad_true = _messages(d.validate_physical({"partition_expiration_days": True}))
    bad_zero = _messages(d.validate_physical({"partition_expiration_days": 0}))
    good = _messages(d.validate_physical({"partition_expiration_days": 7}))
    assert len(bad_true) == 1 and bad_true[0].startswith("partition_expiration_days must be"), bad_true
    assert len(bad_zero) == 1 and bad_zero[0].startswith("partition_expiration_days must be"), bad_zero
    assert good == [], good