# hotdocs-criterion: sha256:be504d98c6eb1238eb7461c6d7ccdf24b56207667872b515dcce654b7a87f54e
import pytest

import type_system


PAIRS = [
    ("string(10)", "string(20)", "widening"),
    ("string(20)", "string(10)", "narrowing"),
    ("char(4)", "string(4)", "widening"),
    ("string(9)", "string", "widening"),
    ("string", "string(9)", "narrowing"),
]


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


@pytest.mark.parametrize("old_text,new_text,expected", PAIRS)
def test_ac_type_005_string_family_classification(old_text, new_text, expected):
    old = type_system.parse_type(old_text)
    new = type_system.parse_type(new_text)
    assert type_system.classify_change(old, new) == expected


def test_ac_type_005_all_pairs_in_order():
    results = [
        type_system.classify_change(
            type_system.parse_type(o), type_system.parse_type(n)
        )
        for o, n, _ in PAIRS
    ]
    assert results == ["widening", "narrowing", "widening", "widening", "narrowing"]


def test_ac_type_005_parsed_shapes_are_string_family():
    s10 = type_system.parse_type("string(10)")
    assert field(s10, "name") == "string"
    assert field(s10, "length") == 10
    c4 = type_system.parse_type("char(4)")
    assert field(c4, "name") == "char"
    assert field(c4, "length") == 4
    s = type_system.parse_type("string")
    assert field(s, "name") == "string"
    assert field(s, "length") is None