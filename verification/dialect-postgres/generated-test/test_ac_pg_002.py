# hotdocs-criterion: sha256:442ef958a9d23d5c57da4ba5583b734652bb03d5de19c88a2cfaae02cee02f15
import pytest

import dialect_postgres


def _is_unsupported_operation(exc):
    return any(cls.__name__ == "UnsupportedOperation" for cls in type(exc).__mro__)


@pytest.fixture
def d():
    return dialect_postgres.dialect()


@pytest.mark.parametrize(
    "logical, expected",
    [
        ("binary(16)", "BYTEA"),
        ("json", "JSONB"),
        ("timestamp_tz", "TIMESTAMPTZ"),
        ("array<string(5)>", "VARCHAR(5)[]"),
        ("array<array<integer>>", "INTEGER[][]"),
    ],
)
def test_render_type_postgres_overrides(d, logical, expected):
    result = d.render_type(logical)
    assert isinstance(result, str)
    assert result.strip() == expected


def test_render_type_all_in_order(d):
    results = [
        d.render_type(t)
        for t in [
            "binary(16)",
            "json",
            "timestamp_tz",
            "array<string(5)>",
            "array<array<integer>>",
        ]
    ]
    assert [r.strip() for r in results] == [
        "BYTEA",
        "JSONB",
        "TIMESTAMPTZ",
        "VARCHAR(5)[]",
        "INTEGER[][]",
    ]


def test_render_type_struct_raises_unsupported_operation(d):
    with pytest.raises(ValueError) as excinfo:
        d.render_type("struct<a:integer>")
    assert _is_unsupported_operation(excinfo.value), (
        "expected UnsupportedOperation, got " + repr(type(excinfo.value))
    )