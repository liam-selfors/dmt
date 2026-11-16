import pytest

import type_system


CASES = [
    ("array<smallint>", "array<integer>", "widening"),
    ("struct<a:integer>", "struct<a:bigint,b:string>", "widening"),
    ("struct<a:integer,b:string>", "struct<a:integer>", "narrowing"),
    ("struct<a:integer>", "struct<A:string>", "narrowing"),
    ("binary(8)", "binary", "widening"),
]


@pytest.mark.parametrize("old_text,new_text,expected", CASES)
def test_classify_change_nested_and_binary(old_text, new_text, expected):
    old = type_system.parse_type(old_text)
    new = type_system.parse_type(new_text)
    result = type_system.classify_change(old, new)
    assert result == expected, (
        f"classify_change({old_text!r}, {new_text!r}) returned {result!r}, "
        f"expected {expected!r}"
    )


def test_classify_change_all_pairs_in_order():
    results = [
        type_system.classify_change(
            type_system.parse_type(o), type_system.parse_type(n)
        )
        for o, n, _ in CASES
    ]
    assert results == [
        "widening",
        "widening",
        "narrowing",
        "narrowing",
        "widening",
    ]