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
def test_classify_change_ac_type_007(old_text, new_text, expected):
    old = type_system.parse_type(old_text)
    new = type_system.parse_type(new_text)
    result = type_system.classify_change(old, new)
    assert result == expected, (
        f"classify_change({old_text!r}, {new_text!r}) returned {result!r}, "
        f"expected {expected!r}"
    )


def test_classify_change_ac_type_007_all_results_in_order():
    results = [
        type_system.classify_change(
            type_system.parse_type(o), type_system.parse_type(n)
        )
        for o, n, _ in CASES
    ]
    assert results == [e for _, _, e in CASES]