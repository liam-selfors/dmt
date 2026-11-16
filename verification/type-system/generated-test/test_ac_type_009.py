import pytest

import type_system


PAIRS = [
    ("integer", "bigint", True),
    ("string(10)", "char(3)", True),
    ("decimal(10,2)", "decimal(18,2)", True),
    ("decimal(10,2)", "decimal(10,3)", False),
    ("uuid", "string", False),
    ("integer", "decimal(10,0)", False),
    ("binary(16)", "binary", True),
    ("date", "timestamp", False),
]


@pytest.mark.parametrize("child_text,parent_text,expected", PAIRS)
def test_fk_compatible_each_pair(child_text, parent_text, expected):
    child = type_system.parse_type(child_text)
    parent = type_system.parse_type(parent_text)
    result = type_system.fk_compatible(child, parent)
    assert isinstance(result, bool)
    assert result is expected, (
        f"fk_compatible({child_text!r}, {parent_text!r}) returned {result!r}, "
        f"expected {expected!r}"
    )


def test_fk_compatible_all_pairs_sequence():
    results = [
        type_system.fk_compatible(
            type_system.parse_type(c), type_system.parse_type(p)
        )
        for c, p, _ in PAIRS
    ]
    assert results == [True, True, True, False, False, False, True, False]