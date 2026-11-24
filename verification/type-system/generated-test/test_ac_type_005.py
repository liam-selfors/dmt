# hotdocs-criterion: sha256:bc1b7ca058798dcfa70989e889174f05abbdeb68eb50c5f5c2440dc83bceac26
import pytest

import type_system


PAIRS = [
    ("string(10)", "string(20)", "widening"),
    ("string(20)", "string(10)", "narrowing"),
    ("char(4)", "string(4)", "widening"),
    ("string(9)", "string", "widening"),
    ("string", "string(9)", "narrowing"),
]


def test_ac_type_005_string_family_classification():
    results = []
    for old_text, new_text, _expected in PAIRS:
        old = type_system.parse_type(old_text)
        new = type_system.parse_type(new_text)
        results.append(type_system.classify_change(old, new))
    expected = [e for _o, _n, e in PAIRS]
    assert results == expected


@pytest.mark.parametrize("old_text,new_text,expected", PAIRS)
def test_ac_type_005_each_pair(old_text, new_text, expected):
    old = type_system.parse_type(old_text)
    new = type_system.parse_type(new_text)
    assert type_system.classify_change(old, new) == expected