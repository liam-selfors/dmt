# hotdocs-criterion: sha256:3f406843d9750793d5542ff5aec945b45ea6820233182080f8fdd5f32481a297
"""AC-DBX-002: Databricks render_type / logical_type mapping (R-DBX-002)."""

import pytest

import dialect_databricks


def _is_unsupported_operation(exc):
    return any(cls.__name__ == "UnsupportedOperation" for cls in type(exc).__mro__)


@pytest.fixture
def d():
    return dialect_databricks.dialect()


@pytest.mark.parametrize(
    "logical, physical",
    [
        ("string(20)", "STRING"),
        ("integer", "INT"),
        ("float32", "FLOAT"),
        ("timestamp", "TIMESTAMP_NTZ"),
        ("timestamp_tz", "TIMESTAMP"),
        ("json", "VARIANT"),
        ("struct<a:integer>", "STRUCT<a: INT>"),
    ],
)
def test_render_type(d, logical, physical):
    assert d.render_type(logical) == physical


def test_render_type_time_unsupported(d):
    with pytest.raises(Exception) as info:
        d.render_type("time")
    assert _is_unsupported_operation(info.value), (
        "expected UnsupportedOperation, got " + repr(type(info.value))
    )
    assert isinstance(info.value, ValueError)


@pytest.mark.parametrize(
    "physical, logical",
    [
        ("INT", "integer"),
        ("TIMESTAMP", "timestamp_tz"),
        ("STRUCT<a: BIGINT>", "struct<a:bigint>"),
        ("VARCHAR(10)", "string"),
    ],
)
def test_logical_type(d, physical, logical):
    assert d.logical_type(physical) == logical