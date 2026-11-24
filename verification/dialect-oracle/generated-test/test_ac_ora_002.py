# hotdocs-criterion: sha256:c8f5bdcdef74531609a5531dda41ddb72563f7baa07dd89723abfcf8b6ad7c4e
import pytest

import dialect_oracle


def _mro_names(exc):
    return [cls.__name__ for cls in type(exc).__mro__]


@pytest.fixture
def d():
    return dialect_oracle.dialect()


@pytest.mark.parametrize(
    "logical, physical",
    [
        ("string", "CLOB"),
        ("string(20)", "VARCHAR2(20 CHAR)"),
        ("string(5000)", "CLOB"),
        ("bigint", "NUMBER(19)"),
        ("boolean", "NUMBER(1)"),
        ("binary(16)", "RAW(16)"),
        ("uuid", "CHAR(36 CHAR)"),
    ],
)
def test_render_type(d, logical, physical):
    assert d.render_type(logical) == physical


def test_render_type_time_unsupported(d):
    with pytest.raises(Exception) as info:
        d.render_type("time")
    names = _mro_names(info.value)
    assert "UnsupportedOperation" in names
    assert isinstance(info.value, ValueError)


@pytest.mark.parametrize(
    "physical, logical",
    [
        ("NUMBER(19)", "bigint"),
        ("NUMBER(8)", "decimal(8,0)"),
        ("VARCHAR2(20 CHAR)", "string(20)"),
        ("BINARY_DOUBLE", "float64"),
        ("NUMBER", "decimal(38,10)"),
    ],
)
def test_logical_type(d, physical, logical):
    assert d.logical_type(physical) == logical