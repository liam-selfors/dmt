# hotdocs-criterion: sha256:9a97c0326415bd166041721bbc481238d25acf6aef10955b68c85e0a07730881
"""AC-TYPE-006: classify_change on integer/decimal pairs (covers R-TYPE-005)."""

import pytest

import type_system


CASES = [
    ("smallint", "bigint", "widening"),
    ("bigint", "integer", "narrowing"),
    ("integer", "decimal(12,2)", "widening"),
    ("integer", "decimal(11,2)", "narrowing"),
    ("decimal(10,2)", "decimal(12,3)", "widening"),
    ("decimal(10,2)", "decimal(10,3)", "narrowing"),
    ("decimal(10,0)", "bigint", "narrowing"),
]


@pytest.mark.parametrize("old_text,new_text,expected", CASES)
def test_classify_change_numeric_pairs(old_text, new_text, expected):
    old = type_system.parse_type(old_text)
    new = type_system.parse_type(new_text)
    result = type_system.classify_change(old, new)
    assert result == expected, (
        "classify_change(" + repr(old_text) + ", " + repr(new_text) + ") returned "
        + repr(result) + ", expected " + repr(expected)
    )


def test_classify_change_numeric_pairs_in_order():
    results = [
        type_system.classify_change(
            type_system.parse_type(old_text), type_system.parse_type(new_text)
        )
        for old_text, new_text, _ in CASES
    ]
    assert results == [
        "widening",
        "narrowing",
        "widening",
        "narrowing",
        "widening",
        "narrowing",
        "narrowing",
    ]