# hotdocs-criterion: sha256:34463eb253b43aecfdae0feacc48a43273d36b8a1a53968c1bb99e076581fca8
import pytest

import type_system


PAIRS = [
    ("string(10)", "string(20)", "widening"),
    ("string(20)", "string(10)", "narrowing"),
    ("char(4)", "string(4)", "widening"),
    ("string(9)", "string", "widening"),
    ("string", "string(9)", "narrowing"),
]


def _build(name, length):
    return type_system.LogicalType(
        name=name,
        length=length,
        precision=None,
        scale=None,
        element=None,
        fields=None,
    )


CONSTRUCTED = {
    "string(10)": ("string", 10),
    "string(20)": ("string", 20),
    "char(4)": ("char", 4),
    "string(4)": ("string", 4),
    "string(9)": ("string", 9),
    "string": ("string", None),
}


@pytest.mark.parametrize("old_text,new_text,expected", PAIRS)
def test_classify_change_string_family_parsed(old_text, new_text, expected):
    old = type_system.parse_type(old_text)
    new = type_system.parse_type(new_text)
    assert type_system.classify_change(old, new) == expected


@pytest.mark.parametrize("old_text,new_text,expected", PAIRS)
def test_classify_change_string_family_constructed(old_text, new_text, expected):
    if not hasattr(type_system, "LogicalType"):
        pytest.skip("LogicalType not exported by type_system")
    old = _build(*CONSTRUCTED[old_text])
    new = _build(*CONSTRUCTED[new_text])
    assert type_system.classify_change(old, new) == expected


def test_classify_change_string_family_sequence():
    results = [
        type_system.classify_change(
            type_system.parse_type(old_text), type_system.parse_type(new_text)
        )
        for old_text, new_text, _ in PAIRS
    ]
    assert results == ["widening", "narrowing", "widening", "widening", "narrowing"]