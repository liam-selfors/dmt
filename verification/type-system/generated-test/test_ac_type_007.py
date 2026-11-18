# hotdocs-criterion: sha256:6f50411abcd7176c1faa72c22a193b01359a8d0beb80110d649f4a15143d7e51
import pytest

import type_system


CASES = [
    ("float32", "float64", "widening"),
    ("integer", "float64", "widening"),
    ("bigint", "float64", "narrowing"),
    ("date", "timestamp", "widening"),
    ("timestamp", "timestamp_tz", "narrowing"),
    ("uuid", "string(36)", "widening"),
    ("uuid", "string(35)", "incompatible"),
    ("integer", "string", "incompatible"),
    ("boolean", "integer", "incompatible"),
    ("decimal(10,2)", "decimal(10,2)", "identical"),
]


@pytest.mark.parametrize("old_text,new_text,expected", CASES)
def test_classify_change_pairs(old_text, new_text, expected):
    old = type_system.parse_type(old_text)
    new = type_system.parse_type(new_text)
    result = type_system.classify_change(old, new)
    assert result == expected, (old_text, new_text, result)


def test_classify_change_all_pairs_in_order():
    results = [
        type_system.classify_change(
            type_system.parse_type(old_text), type_system.parse_type(new_text)
        )
        for old_text, new_text, _ in CASES
    ]
    assert results == [
        "widening",
        "widening",
        "narrowing",
        "widening",
        "narrowing",
        "widening",
        "incompatible",
        "incompatible",
        "incompatible",
        "identical",
    ]