# hotdocs-criterion: sha256:d654576c2e12018ad5f17369027b2a22c36323536eaf492dc0162717b2b2834e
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
def test_ac_type_009_fk_compatible_pair(child_text, parent_text, expected):
    child = type_system.parse_type(child_text)
    parent = type_system.parse_type(parent_text)
    result = type_system.fk_compatible(child, parent)
    assert isinstance(result, bool)
    assert result is expected


def test_ac_type_009_results_sequence():
    results = [
        type_system.fk_compatible(
            type_system.parse_type(c), type_system.parse_type(p)
        )
        for c, p, _ in PAIRS
    ]
    assert results == [True, True, True, False, False, False, True, False]