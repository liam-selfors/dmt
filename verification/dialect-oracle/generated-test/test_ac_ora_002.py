# hotdocs-criterion: sha256:562faad04372fafa34019529b935cd1cb64d6704235f0e6b78172a7f5c4dce45
"""AC-ORA-002: Oracle render_type and logical_type follow OracleMapping.md."""

import pytest

import dialect_oracle


def _norm_logical(text):
    # Canonical logical text; tolerate incidental whitespace only.
    return "".join(str(text).split())


@pytest.fixture
def d():
    return dialect_oracle.dialect()


@pytest.mark.parametrize(
    "logical, expected",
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
def test_render_type(d, logical, expected):
    assert d.render_type(logical) == expected


def test_render_type_time_unsupported(d):
    with pytest.raises(ValueError) as excinfo:
        d.render_type("time")
    names = [cls.__name__ for cls in type(excinfo.value).__mro__]
    assert "UnsupportedOperation" in names


@pytest.mark.parametrize(
    "physical, expected",
    [
        ("NUMBER(19)", "bigint"),
        ("NUMBER(8)", "decimal(8,0)"),
        ("VARCHAR2(20 CHAR)", "string(20)"),
        ("BINARY_DOUBLE", "float64"),
        ("NUMBER", "decimal(38,10)"),
    ],
)
def test_logical_type(d, physical, expected):
    assert _norm_logical(d.logical_type(physical)) == expected