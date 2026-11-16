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
def test_ac_type_006_numeric_widening_and_narrowing(old_text, new_text, expected):
    old = type_system.parse_type(old_text)
    new = type_system.parse_type(new_text)
    result = type_system.classify_change(old, new)
    assert result == expected, (
        f"classify_change({old_text!r}, {new_text!r}) returned {result!r}, "
        f"expected {expected!r}"
    )


def test_ac_type_006_full_sequence():
    results = [
        type_system.classify_change(
            type_system.parse_type(o), type_system.parse_type(n)
        )
        for o, n, _ in CASES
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


def test_ac_type_006_with_directly_constructed_types():
    LT = type_system.LogicalType

    def make(name, precision=None, scale=None):
        return LT(
            name=name,
            length=None,
            precision=precision,
            scale=scale,
            element=None,
            fields=None,
        )

    pairs = [
        (make("smallint"), make("bigint")),
        (make("bigint"), make("integer")),
        (make("integer"), make("decimal", 12, 2)),
        (make("integer"), make("decimal", 11, 2)),
        (make("decimal", 10, 2), make("decimal", 12, 3)),
        (make("decimal", 10, 2), make("decimal", 10, 3)),
        (make("decimal", 10, 0), make("bigint")),
    ]
    results = [type_system.classify_change(o, n) for o, n in pairs]
    assert results == [
        "widening",
        "narrowing",
        "widening",
        "narrowing",
        "widening",
        "narrowing",
        "narrowing",
    ]