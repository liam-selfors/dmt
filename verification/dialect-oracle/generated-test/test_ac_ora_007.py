# hotdocs-criterion: sha256:178f648e6c7fbc5f015ef061051623abd06678d015c61fc798155322c13ebe43
import dialect_oracle


def test_ac_ora_007_normalize_default():
    d = dialect_oracle.dialect()
    inputs = ["'x' \n", "SYSDATE", "systimestamp ", "CURRENT_TIMESTAMP", "1", None]
    expected = ["'x'", "current_date", "current_timestamp", "current_timestamp", "1", None]
    results = [d.normalize_default(raw) for raw in inputs]
    assert results == expected