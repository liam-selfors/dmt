# hotdocs-criterion: sha256:05b6e3ab0a06e891aefc6fc78e703757dca5c29c6c70a77d0b77f683f4eba113
"""AC-TYPE-006: classify_change on integer and decimal pairs (covers R-TYPE-005)."""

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
def test_ac_type_006_each_pair(old_text, new_text, expected):
    old = type_system.parse_type(old_text)
    new = type_system.parse_type(new_text)
    result = type_system.classify_change(old, new)
    assert result == expected, (
        "classify_change(" + repr(old_text) + ", " + repr(new_text) + ") returned "
        + repr(result) + ", expected " + repr(expected)
    )


def test_ac_type_006_sequence():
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