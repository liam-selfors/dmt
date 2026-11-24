# hotdocs-criterion: sha256:e4efa1be565adba23ff27b1697d1f5fb1e5fdebdceed3238558834673ccee8ec
import dialect_duckdb


def test_ac_duck_007_validate_physical_rejects_every_key():
    d = dialect_duckdb.dialect()

    empty_result = d.validate_physical({})
    cluster_result = d.validate_physical({"cluster_by": ["a"]})

    assert list(empty_result) == []
    assert list(cluster_result) == ["unknown physical option cluster_by"]