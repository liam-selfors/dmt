# hotdocs-criterion: sha256:5c7adaea22267cf1c54df0fd0fcb6b609be2d25e7dd0b6e9d9428d125bb962c5
"""AC-TSQL-010: render_type per T-SQL variant (covers R-TSQL-002)."""

import pytest

import dialect_tsql


def _norm(text):
    return "".join(str(text).split()).upper()


def _is_unsupported(exc):
    return any(cls.__name__ == "UnsupportedOperation" for cls in type(exc).__mro__)


UNSUPPORTED = object()

INPUTS = ["char(3)", "binary", "binary(16)", "geography", "string", "json"]

EXPECTED = {
    "sqlserver": [
        "NCHAR(3)",
        "VARBINARY(MAX)",
        "VARBINARY(16)",
        "GEOGRAPHY",
        "NVARCHAR(MAX)",
        "NVARCHAR(MAX)",
    ],
    "synapse": [
        "NCHAR(3)",
        "VARBINARY(8000)",
        "VARBINARY(16)",
        UNSUPPORTED,
        "NVARCHAR(4000)",
        "NVARCHAR(4000)",
    ],
    "fabric": [
        "CHAR(3)",
        "VARBINARY(8000)",
        "VARBINARY(16)",
        UNSUPPORTED,
        "VARCHAR(8000)",
        "VARCHAR(8000)",
    ],
}

CASES = [
    (variant, logical, expected)
    for variant, results in EXPECTED.items()
    for logical, expected in zip(INPUTS, results)
]


@pytest.mark.parametrize(
    "variant,logical,expected",
    CASES,
    ids=[v + "-" + l for v, l, _ in CASES],
)
def test_render_type_per_variant(variant, logical, expected):
    d = dialect_tsql.dialect(variant)
    if expected is UNSUPPORTED:
        with pytest.raises(Exception) as info:
            d.render_type(logical)
        assert _is_unsupported(info.value), (
            "expected UnsupportedOperation for " + repr(logical) + " on "
            + repr(variant) + ", got " + repr(type(info.value).__name__)
        )
        assert isinstance(info.value, ValueError)
    else:
        result = d.render_type(logical)
        assert isinstance(result, str)
        assert _norm(result) == _norm(expected), (
            variant + " render_type(" + repr(logical) + ") = " + repr(result)
            + ", expected " + repr(expected)
        )


def test_default_variant_is_sqlserver():
    d = dialect_tsql.dialect()
    assert _norm(d.render_type("string")) == "NVARCHAR(MAX)"
    assert _norm(d.render_type("binary")) == "VARBINARY(MAX)"
    assert _norm(d.render_type("geography")) == "GEOGRAPHY"