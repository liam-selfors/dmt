# hotdocs-criterion: sha256:3526bd177e69a4d918983a092e71fbbeb2d384adc95a3ac966ecaf6271251b76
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
def test_classify_change_pair(old_text, new_text, expected):
    old = type_system.parse_type(old_text)
    new = type_system.parse_type(new_text)
    result = type_system.classify_change(old, new)
    assert result == expected, (
        "classify_change(" + repr(old_text) + ", " + repr(new_text) + ") returned "
        + repr(result) + ", expected " + repr(expected)
    )


def test_classify_change_all_pairs_in_order():
    results = [
        type_system.classify_change(
            type_system.parse_type(old_text), type_system.parse_type(new_text)
        )
        for old_text, new_text, _ in CASES
    ]
    assert results == [expected for _, _, expected in CASES]