# hotdocs-criterion: sha256:7f9cd02e39cabc360968d318107bf5bcc5595b9b0d58d1d3a6621c3abf993ad0
"""AC-RS-002: Redshift render_type and logical_type follow RedshiftMapping.md."""

import pytest

import dialect_redshift


def _is_unsupported_operation(exc):
    """True when exc is dialect-core's UnsupportedOperation (a ValueError)."""
    names = [cls.__name__ for cls in type(exc).__mro__]
    return "UnsupportedOperation" in names and isinstance(exc, ValueError)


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
    assert d.render_type(logical) == expected


def test_render_type_string_over_max_raises_unsupported_operation(d):
    with pytest.raises(ValueError) as excinfo:
        d.render_type("string(70000)")
    assert _is_unsupported_operation(excinfo.value), (
        "expected UnsupportedOperation, got " + repr(type(excinfo.value))
    )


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
    assert d.logical_type(physical) == expected


def test_all_results_in_order(d):
    results = []
    for t in ["string", "string(70000)", "json", "uuid", "array<integer>", "binary(16)"]:
        try:
            results.append(d.render_type(t))
        except ValueError as exc:
            if _is_unsupported_operation(exc):
                results.append("UnsupportedOperation")
            else:
                raise
    logical = [
        d.logical_type(p)
        for p in ["character varying(20)", "super", "varbyte(65535)", "double precision"]
    ]
    assert results == [
        "VARCHAR(65535)",
        "UnsupportedOperation",
        "SUPER",
        "CHAR(36)",
        "SUPER",
        "VARBYTE(16)",
    ]
    assert logical == ["string(20)", "json", "binary", "float64"]