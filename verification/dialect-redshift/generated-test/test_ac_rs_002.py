# hotdocs-criterion: sha256:25ff1fc072bcc6f3fe38798c050226ccae42fecc8057308d0097e8ed86ac17b7
"""AC-RS-002: Redshift render_type / logical_type mapping (R-RS-002)."""

import pytest

import dialect_redshift


def _is_unsupported(exc):
    return any(cls.__name__ == "UnsupportedOperation" for cls in type(exc).__mro__)


@pytest.fixture
def d():
    return dialect_redshift.dialect()


@pytest.mark.parametrize(
    "logical, physical",
    [
        ("string", "VARCHAR(65535)"),
        ("json", "SUPER"),
        ("uuid", "CHAR(36)"),
        ("array<integer>", "SUPER"),
        ("binary(16)", "VARBYTE(16)"),
    ],
)
def test_render_type(d, logical, physical):
    assert d.render_type(logical) == physical


def test_render_type_string_over_max_is_unsupported(d):
    with pytest.raises(Exception) as excinfo:
        d.render_type("string(70000)")
    assert _is_unsupported(excinfo.value), (
        "expected UnsupportedOperation, got " + repr(type(excinfo.value))
    )
    assert isinstance(excinfo.value, ValueError)


@pytest.mark.parametrize(
    "physical, logical",
    [
        ("character varying(20)", "string(20)"),
        ("super", "json"),
        ("varbyte(65535)", "binary"),
        ("double precision", "float64"),
    ],
)
def test_logical_type(d, physical, logical):
    assert d.logical_type(physical) == logical