# hotdocs-criterion: sha256:97c7b6f1c1afc51ee985e5529bd2ff54a578cae44269646d76f19c9c6218cf2e
import pytest

import type_system


PAIRS = [
    ("integer", "bigint"),
    ("string(10)", "char(3)"),
    ("decimal(10,2)", "decimal(18,2)"),
    ("decimal(10,2)", "decimal(10,3)"),
    ("uuid", "string"),
    ("integer", "decimal(10,0)"),
    ("binary(16)", "binary"),
    ("date", "timestamp"),
]

EXPECTED = [True, True, True, False, False, False, True, False]


@pytest.mark.parametrize(
    "child_text,parent_text,expected",
    [(c, p, e) for (c, p), e in zip(PAIRS, EXPECTED)],
)
def test_fk_compatible_pair(child_text, parent_text, expected):
    child = type_system.parse_type(child_text)
    parent = type_system.parse_type(parent_text)
    result = type_system.fk_compatible(child, parent)
    assert isinstance(result, bool)
    assert result is expected, (child_text, parent_text, result)


def test_fk_compatible_all_pairs_in_order():
    results = [
        type_system.fk_compatible(
            type_system.parse_type(c), type_system.parse_type(p)
        )
        for c, p in PAIRS
    ]
    assert results == EXPECTED