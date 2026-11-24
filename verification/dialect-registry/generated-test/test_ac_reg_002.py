# hotdocs-criterion: sha256:6f24dc28afec5c8a98f2ca9851639fcbf1522a5b6f5a897f8678cde4e2bd1b67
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


def test_adapter_types_returns_sorted_ten():
    result = dialect_registry.adapter_types()
    assert list(result) == EXPECTED
    assert list(result) == sorted(result)
    assert len(result) == 10


def test_get_dialect_unknown_raises_listing_adapters():
    with pytest.raises(dialect_registry.UnknownAdapterError) as excinfo:
        dialect_registry.get_dialect("mysql")
    assert isinstance(excinfo.value, ValueError)
    message = str(excinfo.value)
    assert "snowflake" in message
    for name in EXPECTED:
        assert name in message


def test_unknown_adapter_error_is_value_error_subclass():
    assert issubclass(dialect_registry.UnknownAdapterError, ValueError)