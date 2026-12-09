# hotdocs-criterion: sha256:9c909e4e6dc34dc3420c5c0540cbdfc827d08c901f125abdea976ef8ed10d003
"""AC-PG-002: PostgreSQL render_type overrides (R-PG-002)."""

import pytest

import dialect_postgres


def _is_unsupported_operation(exc):
    return any(cls.__name__ == "UnsupportedOperation" for cls in type(exc).__mro__)


@pytest.fixture
def d():
    return dialect_postgres.dialect()


@pytest.mark.parametrize(
    "type_text, expected",
    [
        ("binary(16)", "BYTEA"),
        ("json", "JSONB"),
        ("timestamp_tz", "TIMESTAMPTZ"),
        ("array<string(5)>", "VARCHAR(5)[]"),
        ("array<array<integer>>", "INTEGER[][]"),
    ],
)
def test_render_type_postgres_overrides(d, type_text, expected):
    assert d.render_type(type_text) == expected


def test_render_type_struct_raises_unsupported_operation(d):
    with pytest.raises(ValueError) as excinfo:
        d.render_type("struct<a:integer>")
    assert _is_unsupported_operation(excinfo.value), (
        "expected UnsupportedOperation, got " + repr(type(excinfo.value))
    )