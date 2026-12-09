# hotdocs-criterion: sha256:d7eb687b660cc454ec966609e9baf905875d061f70ecb536c6fb52f8b65ff41e
"""AC-TYPE-009: fk_compatible over a fixed set of child/parent pairs (R-TYPE-006)."""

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
def test_fk_compatible_pair(child_text, parent_text, expected):
    child = type_system.parse_type(child_text)
    parent = type_system.parse_type(parent_text)
    result = type_system.fk_compatible(child, parent)
    assert isinstance(result, bool), (child_text, parent_text, result)
    assert result is expected, (child_text, parent_text, result)


def test_fk_compatible_all_pairs_in_order():
    results = [
        type_system.fk_compatible(
            type_system.parse_type(child_text),
            type_system.parse_type(parent_text),
        )
        for child_text, parent_text, _ in PAIRS
    ]
    assert results == [True, True, True, False, False, False, True, False]