# hotdocs-criterion: sha256:48bd3d3cf2dfa2aff2fc2f3c24463de2d39bfeacbee831b2d748578a13ae3e2f
import dialect_oracle


def test_ac_ora_007_normalize_default():
    d = dialect_oracle.dialect()
    inputs = ["'x' \n", "SYSDATE", "systimestamp ", "CURRENT_TIMESTAMP", "1", None]
    expected = ["'x'", "current_date", "current_timestamp", "current_timestamp", "1", None]
    results = [d.normalize_default(raw) for raw in inputs]
    assert results == expected