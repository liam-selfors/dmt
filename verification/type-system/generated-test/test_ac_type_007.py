# hotdocs-criterion: sha256:e79a057555fd81a3e90f6c853581a2d36c159ebe9369b6a1b95ddddce9e43bde
"""AC-TYPE-007: classify_change over a fixed set of type pairs.

Covers: R-TYPE-005
"""

import pytest

import type_system


PAIRS = [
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


def _classify(old_text, new_text):
    old = type_system.parse_type(old_text)
    new = type_system.parse_type(new_text)
    return type_system.classify_change(old, new)


@pytest.mark.parametrize(
    "old_text,new_text,expected",
    PAIRS,
    ids=[old + "->" + new for old, new, _ in PAIRS],
)
def test_classify_change_pair(old_text, new_text, expected):
    result = _classify(old_text, new_text)
    assert result == expected, (
        "classify_change("
        + repr(old_text)
        + ", "
        + repr(new_text)
        + ") returned "
        + repr(result)
        + ", expected "
        + repr(expected)
    )


def test_classify_change_all_pairs_in_order():
    results = [_classify(old, new) for old, new, _ in PAIRS]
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