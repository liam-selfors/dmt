# hotdocs-criterion: sha256:76f82fd912cd5771bab4dd50c9fe09ee8010ef6fa57f1db495dd26ff52411ce4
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
def test_ac_type_006_integer_and_decimal_classification(old_text, new_text, expected):
    old = type_system.parse_type(old_text)
    new = type_system.parse_type(new_text)
    result = type_system.classify_change(old, new)
    assert result == expected, (old_text, new_text, result)


def test_ac_type_006_all_results_in_order():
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