# hotdocs-criterion: sha256:d5ab80344c537fc047218edae9dd183cf8fce4cce91eb7bffc8cd1f7cbc0db6b
import pytest

import dialect_redshift


def _is_unsupported(exc):
    return any(cls.__name__ == "UnsupportedOperation" for cls in type(exc).__mro__)


@pytest.fixture
def d():
    return dialect_redshift.dialect()


@pytest.mark.parametrize(
    "logical, expected",
    [
        ("string", "VARCHAR(65535)"),
        ("json", "SUPER"),
        ("uuid", "CHAR(36)"),
        ("array<integer>", "SUPER"),
        ("binary(16)", "VARBYTE(16)"),
    ],
)
def test_render_type(d, logical, expected):
    assert str(d.render_type(logical)).strip() == expected


def test_render_type_string_too_long_raises_unsupported(d):
    with pytest.raises(ValueError) as info:
        d.render_type("string(70000)")
    assert _is_unsupported(info.value), type(info.value).__mro__


@pytest.mark.parametrize(
    "physical, expected",
    [
        ("character varying(20)", "string(20)"),
        ("super", "json"),
        ("varbyte(65535)", "binary"),
        ("double precision", "float64"),
    ],
)
def test_logical_type(d, physical, expected):
    assert str(d.logical_type(physical)).strip() == expected