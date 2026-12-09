# hotdocs-criterion: sha256:860c88c08670c4384282f45be1dfd8a1ded6f626fe51cf27de38a06e42de0c69
import pytest

import dialect_duckdb


def _is_unsupported_operation(exc):
    return any(cls.__name__ == "UnsupportedOperation" for cls in type(exc).__mro__)


@pytest.fixture
def d():
    return dialect_duckdb.dialect()


@pytest.mark.parametrize(
    "logical, expected",
    [
        ("char(3)", "VARCHAR(3)"),
        ("float32", "FLOAT"),
        ("float64", "DOUBLE"),
        ("binary(16)", "BLOB"),
        ("timestamp_tz", "TIMESTAMPTZ"),
        ("array<bigint>", "BIGINT[]"),
        ("struct<a:integer,Order:string>", 'STRUCT(a INTEGER, "Order" VARCHAR)'),
    ],
)
def test_render_type_duckdb_overrides(d, logical, expected):
    assert d.render_type(logical) == expected


def test_render_type_geography_raises_unsupported_operation(d):
    with pytest.raises(ValueError) as excinfo:
        d.render_type("geography")
    assert _is_unsupported_operation(excinfo.value), (
        "expected UnsupportedOperation, got " + repr(type(excinfo.value))
    )