# hotdocs-criterion: sha256:aad3e3fb17417d05cbed137b6d400e0a5734575035e5e95e4c663011b739b671
import pytest

import dialect_databricks


def _is_unsupported_operation(exc):
    return any(cls.__name__ == "UnsupportedOperation" for cls in type(exc).__mro__)


@pytest.fixture
def d():
    return dialect_databricks.dialect()


@pytest.mark.parametrize(
    "logical, expected",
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
def test_render_type(d, logical, expected):
    assert d.render_type(logical) == expected


def test_render_type_time_unsupported(d):
    with pytest.raises(Exception) as excinfo:
        d.render_type("time")
    assert _is_unsupported_operation(excinfo.value), (
        "expected UnsupportedOperation, got " + repr(type(excinfo.value))
    )
    assert isinstance(excinfo.value, ValueError)


@pytest.mark.parametrize(
    "physical, expected",
    [
        ("INT", "integer"),
        ("TIMESTAMP", "timestamp_tz"),
        ("STRUCT<a: BIGINT>", "struct<a:bigint>"),
        ("VARCHAR(10)", "string"),
    ],
)
def test_logical_type(d, physical, expected):
    assert d.logical_type(physical) == expected