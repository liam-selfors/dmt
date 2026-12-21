# hotdocs-criterion: sha256:e976181df7083e062263eac00eb5e9c7e9562a5c6187299b15698a286256bdb0
"""AC-TSQL-002: render_type / logical_type follow the variant's column of TSQLMapping.md.

Covers: R-TSQL-002
"""

import pytest

import dialect_tsql


UNSUPPORTED = object()

LOGICAL_INPUTS = ["string", "string(5000)", "timestamp_tz", "boolean", "uuid", "json"]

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


def _is_unsupported_operation(exc):
    return any(cls.__name__ == "UnsupportedOperation" for cls in type(exc).__mro__)


CASES = [
    (variant, logical, expected)
    for variant, outputs in EXPECTED.items()
    for logical, expected in zip(LOGICAL_INPUTS, outputs)
]


@pytest.mark.parametrize(
    "variant,logical,expected",
    CASES,
    ids=[v + "-" + l for v, l, _ in CASES],
)
def test_render_type_per_variant(variant, logical, expected):
    d = dialect_tsql.dialect(variant)
    if expected is UNSUPPORTED:
        with pytest.raises(ValueError) as info:
            d.render_type(logical)
        assert _is_unsupported_operation(info.value), (
            "expected UnsupportedOperation, got " + type(info.value).__name__
        )
    else:
        result = d.render_type(logical)
        assert isinstance(result, str)
        assert result.strip() == expected


def test_default_variant_is_sqlserver_for_render_type():
    d = dialect_tsql.dialect()
    got = [d.render_type(t).strip() for t in LOGICAL_INPUTS]
    assert got == EXPECTED["sqlserver"]


@pytest.mark.parametrize("variant", ["sqlserver", "synapse", "fabric"])
def test_logical_type(variant):
    d = dialect_tsql.dialect(variant)
    assert str(d.logical_type("NVARCHAR(20)")).strip() == "string(20)"
    assert str(d.logical_type("DATETIME2(7)")).strip() == "timestamp"