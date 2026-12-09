# hotdocs-criterion: sha256:0677ee76aefd49eeba77bcb365cc805571eb23c222eb3e87d7a09dfa8478ad39
"""AC-TYPE-008: classify_change on array, struct and binary pairs.

Covers: R-TYPE-005
"""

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
def test_ac_type_008_classify_change_pair(old_text, new_text, expected):
    old = type_system.parse_type(old_text)
    new = type_system.parse_type(new_text)
    result = type_system.classify_change(old, new)
    assert result == expected, (
        "classify_change(" + repr(old_text) + ", " + repr(new_text) + ") returned "
        + repr(result) + ", expected " + repr(expected)
    )


def test_ac_type_008_results_in_order():
    results = [
        type_system.classify_change(
            type_system.parse_type(old_text), type_system.parse_type(new_text)
        )
        for old_text, new_text, _ in CASES
    ]
    assert results == ["widening", "widening", "narrowing", "narrowing", "widening"]