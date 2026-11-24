# hotdocs-criterion: sha256:b44739b628247f02d0b42d50a4675269e7ea2d7ecb0d1e6a41de0fe26c7c00b7
import pytest

import dialect_tsql


TYPES = ["string", "string(5000)", "timestamp_tz", "boolean", "uuid", "json"]

UNSUPPORTED = object()

EXPECTED = {
    "sqlserver": [
        "NVARCHAR(MAX)",
        "NVARCHAR(MAX)",
        "DATETIMEOFFSET",
        "BIT",
        "UNIQUEIDENTIFIER",
        "NVARCHAR(MAX)",
    ],
    "synapse": [
        "NVARCHAR(4000)",
        UNSUPPORTED,
        "DATETIMEOFFSET",
        "BIT",
        "UNIQUEIDENTIFIER",
        "NVARCHAR(4000)",
    ],
    "fabric": [
        "VARCHAR(8000)",
        "VARCHAR(5000)",
        UNSUPPORTED,
        "BIT",
        "UNIQUEIDENTIFIER",
        "VARCHAR(8000)",
    ],
}


def _norm_physical(text):
    return "".join(str(text).split()).upper()


def _is_unsupported(exc):
    return any(cls.__name__ == "UnsupportedOperation" for cls in type(exc).__mro__)


CASES = [
    (variant, type_text, expected)
    for variant, values in EXPECTED.items()
    for type_text, expected in zip(TYPES, values)
]


@pytest.mark.parametrize("variant,type_text,expected", CASES)
def test_render_type_per_variant(variant, type_text, expected):
    d = dialect_tsql.dialect(variant)
    if expected is UNSUPPORTED:
        with pytest.raises(Exception) as excinfo:
            d.render_type(type_text)
        assert _is_unsupported(excinfo.value), (
            "expected UnsupportedOperation, got " + repr(excinfo.value)
        )
        assert isinstance(excinfo.value, ValueError)
    else:
        result = d.render_type(type_text)
        assert _norm_physical(result) == _norm_physical(expected)


def test_default_variant_is_sqlserver_mapping():
    d = dialect_tsql.dialect()
    assert _norm_physical(d.render_type("string")) == "NVARCHAR(MAX)"


@pytest.mark.parametrize("variant", ["sqlserver", "synapse", "fabric"])
def test_logical_type(variant):
    d = dialect_tsql.dialect(variant)
    assert "".join(str(d.logical_type("NVARCHAR(20)")).split()) == "string(20)"
    assert str(d.logical_type("DATETIME2(7)")).strip() == "timestamp"