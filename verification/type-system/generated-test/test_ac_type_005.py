import pytest

import type_system


PAIRS = [
    ("string(10)", "string(20)", "widening"),
    ("string(20)", "string(10)", "narrowing"),
    ("char(4)", "string(4)", "widening"),
    ("string(9)", "string", "widening"),
    ("string", "string(9)", "narrowing"),
]


@pytest.mark.parametrize("old_text,new_text,expected", PAIRS)
def test_ac_type_005_string_family_changes(old_text, new_text, expected):
    old = type_system.parse_type(old_text)
    new = type_system.parse_type(new_text)
    assert type_system.classify_change(old, new) == expected


def test_ac_type_005_sequence_of_results():
    results = [
        type_system.classify_change(
            type_system.parse_type(o), type_system.parse_type(n)
        )
        for o, n, _ in PAIRS
    ]
    assert results == [
        "widening",
        "narrowing",
        "widening",
        "widening",
        "narrowing",
    ]