# hotdocs-criterion: sha256:d65b1153179160c5d170bec26b66b810bf651a325150cc083190390861d6f24a
"""AC-SCH-007 (covers R-SCH-006): Field mapping type/column exclusivity and
alternative-form issues in the api section."""

import pytest

import model_schema


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _doc(f):
    return {"version": 1, "api": {"shapes": {"S": {"f": f}}}}


def _issues(f):
    result = model_schema.validate(_doc(f))
    issues = list(result)
    return [(field(i, "pointer"), field(i, "message")) for i in issues]


@pytest.mark.parametrize(
    "f",
    [
        {"type": "integer", "column": "a.b"},
        {"nullable": True},
    ],
    ids=["both-type-and-column", "neither-type-nor-column"],
)
def test_type_and_column_exactly_one(f):
    assert _issues(f) == [
        ("/api/shapes/S/f", "exactly one of type or column is required")
    ]


def test_field_not_string_list_or_mapping():
    assert _issues(5) == [
        ("/api/shapes/S/f", "must be a string, a list or a mapping")
    ]


def test_type_not_string_or_list():
    assert _issues({"type": 5}) == [
        ("/api/shapes/S/f/type", "must be a string or a list")
    ]


def test_nullable_not_boolean_reported_at_value():
    assert _issues({"type": "integer", "nullable": "yes"}) == [
        ("/api/shapes/S/f/nullable", "must be a boolean")
    ]


def test_list_of_one_type_is_valid():
    assert _issues(["integer"]) == []