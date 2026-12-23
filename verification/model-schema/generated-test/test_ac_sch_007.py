# hotdocs-criterion: sha256:1892fb80eeec9679b4c930e1b5336d537bd916d4a24d70b8c8483557f951513f
"""AC-SCH-007: Field mappings of the api section need exactly one of type or column;
values of the wrong form give one issue, reported at the offending value."""

import pytest

import model_schema


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _document(f):
    return {"version": 1, "api": {"shapes": {"S": {"f": f}}}}


def _issues(data):
    result = model_schema.validate(data)
    return [(field(issue, "pointer"), field(issue, "message")) for issue in result]


CASES = [
    (
        {"type": "integer", "column": "a.b"},
        [("/api/shapes/S/f", "exactly one of type or column is required")],
    ),
    (
        {"nullable": True},
        [("/api/shapes/S/f", "exactly one of type or column is required")],
    ),
    (
        5,
        [("/api/shapes/S/f", "must be a string, a list or a mapping")],
    ),
    (
        {"type": 5},
        [("/api/shapes/S/f/type", "must be a string or a list")],
    ),
    (
        {"type": "integer", "nullable": "yes"},
        [("/api/shapes/S/f/nullable", "must be a boolean")],
    ),
    (
        ["integer"],
        [],
    ),
]


@pytest.mark.parametrize(
    "value, expected",
    CASES,
    ids=["both", "neither", "integer", "type-integer", "nullable-string", "list"],
)
def test_ac_sch_007_field_forms(value, expected):
    issues = _issues(_document(value))
    assert issues == expected