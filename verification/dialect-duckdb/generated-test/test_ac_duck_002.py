# hotdocs-criterion: sha256:feaa0e08cf5a0864beaa8c2966c73a3de5a972769cf1c36e77dc0a8a364bbf03
"""AC-DUCK-002: DuckDB render_type overrides (covers R-DUCK-002)."""

import pytest

import dialect_duckdb


def _is_unsupported_operation(exc):
    # UnsupportedOperation is dialect-core's class, loaded at run time by
    # file path; identify it by name in the MRO rather than by import.
    names = [cls.__name__ for cls in type(exc).__mro__]
    return "UnsupportedOperation" in names and isinstance(exc, ValueError)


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
def test_render_type_overrides(d, logical, expected):
    assert d.render_type(logical) == expected


def test_geography_raises_unsupported_operation(d):
    with pytest.raises(Exception) as excinfo:
        d.render_type("geography")
    assert _is_unsupported_operation(excinfo.value), (
        "expected UnsupportedOperation, got " + repr(type(excinfo.value))
    )