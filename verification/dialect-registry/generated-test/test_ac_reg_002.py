# hotdocs-criterion: sha256:7a244cf7478a8b5a2cda1fd3547ac5861382bfd3e15c44c6ba65b3284570e29b
import pytest

import dialect_registry


EXPECTED = [
    "bigquery",
    "databricks",
    "duckdb",
    "fabric",
    "oracle",
    "postgres",
    "redshift",
    "snowflake",
    "sqlserver",
    "synapse",
]


def test_adapter_types_sorted_and_unknown_adapter_error():
    types = dialect_registry.adapter_types()
    assert list(types) == EXPECTED

    with pytest.raises(dialect_registry.UnknownAdapterError) as excinfo:
        dialect_registry.get_dialect("mysql")

    assert isinstance(excinfo.value, ValueError)
    assert "snowflake" in str(excinfo.value)


def test_unknown_adapter_error_lists_every_adapter_type():
    with pytest.raises(dialect_registry.UnknownAdapterError) as excinfo:
        dialect_registry.get_dialect("mysql")
    message = str(excinfo.value)
    for name in EXPECTED:
        assert name in message