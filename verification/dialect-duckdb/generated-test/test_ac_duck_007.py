# hotdocs-criterion: sha256:4028558f4768fc3c538f8afcbfa70c67ce1f4cc3ed2aabe4f3e3f8fbb8eac705
"""AC-DUCK-007 (covers R-DUCK-008): DuckDB has no physical options.

Given dialect()
When validate_physical is called with {} and {"cluster_by": ["a"]}
Then the results are [] and ["unknown physical option cluster_by"]
"""

import dialect_duckdb


def test_validate_physical_empty_options_returns_no_messages():
    d = dialect_duckdb.dialect()
    result = d.validate_physical({})
    assert list(result) == []


def test_validate_physical_cluster_by_is_unknown():
    d = dialect_duckdb.dialect()
    result = d.validate_physical({"cluster_by": ["a"]})
    assert list(result) == ["unknown physical option cluster_by"]


def test_validate_physical_both_calls_on_same_dialect():
    d = dialect_duckdb.dialect()
    first = d.validate_physical({})
    second = d.validate_physical({"cluster_by": ["a"]})
    assert [list(first), list(second)] == [[], ["unknown physical option cluster_by"]]