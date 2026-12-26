# hotdocs-criterion: sha256:a51be78ca4ea38c47dc358e32c5074e49d9c32403c0f40c0528c047b1eb20950
import pytest

import model_schema


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def doc(f):
    return {"version": 1, "api": {"shapes": {"S": {"f": f}}}}


def issue_pairs(issues):
    return [(field(i, "pointer"), field(i, "message")) for i in issues]


@pytest.mark.parametrize(
    "f, expected",
    [
        (
            {"type": "integer", "column": "a.b"},
            ("/api/shapes/S/f", "exactly one of type or column is required"),
        ),
        (
            {"nullable": True},
            ("/api/shapes/S/f", "exactly one of type or column is required"),
        ),
        (
            5,
            ("/api/shapes/S/f", "must be a string, a list or a mapping"),
        ),
        (
            {"type": 5},
            ("/api/shapes/S/f/type", "must be a string or a list"),
        ),
        (
            {"type": "integer", "nullable": "yes"},
            ("/api/shapes/S/f/nullable", "must be a boolean"),
        ),
    ],
    ids=["both", "neither", "int-field", "int-type", "str-nullable"],
)
def test_field_gives_exactly_one_issue(f, expected):
    issues = model_schema.validate(doc(f))
    assert isinstance(issues, list)
    assert issue_pairs(issues) == [expected]


def test_list_of_one_type_is_valid():
    issues = model_schema.validate(doc(["integer"]))
    assert isinstance(issues, list)
    assert issue_pairs(issues) == []