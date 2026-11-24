# hotdocs-criterion: sha256:bb965bd1ce94371ba63db64947c299d51d1d4f2679ac72990ae636378564b35e
import pytest

import dialect_tsql


TYPES = ["char(3)", "binary", "binary(16)", "geography", "string", "json"]

UNSUPPORTED = object()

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


def _is_unsupported_operation(exc):
    return any(cls.__name__ == "UnsupportedOperation" for cls in type(exc).__mro__)


CASES = [
    (variant, type_text, expected)
    for variant, results in EXPECTED.items()
    for type_text, expected in zip(TYPES, results)
]


@pytest.mark.parametrize(
    "variant,type_text,expected",
    CASES,
    ids=[v + "-" + t for v, t, _ in CASES],
)
def test_render_type_per_variant(variant, type_text, expected):
    d = dialect_tsql.dialect(variant)
    if expected is UNSUPPORTED:
        with pytest.raises(ValueError) as excinfo:
            d.render_type(type_text)
        assert _is_unsupported_operation(excinfo.value), (
            "expected UnsupportedOperation, got " + type(excinfo.value).__name__
        )
    else:
        rendered = d.render_type(type_text)
        assert isinstance(rendered, str)
        assert rendered.strip() == expected


def test_default_variant_is_sqlserver():
    d = dialect_tsql.dialect()
    assert d.render_type("char(3)").strip() == "NCHAR(3)"
    assert d.render_type("binary").strip() == "VARBINARY(MAX)"
    assert d.render_type("geography").strip() == "GEOGRAPHY"