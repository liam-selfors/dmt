# hotdocs-criterion: sha256:32ce78fb8a411e6be7d41b7002ee296ac18c4f24e2d0c946acb0cd118ec6b640
import dataclasses

import pytest

import type_system


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def test_ac_type_010_equivalent_types_are_equal_hashable_and_immutable():
    a = type_system.parse_type("VARCHAR( 20 )")
    b = type_system.parse_type("string(20)")

    # They compare equal and hash equally.
    assert a == b
    assert hash(a) == hash(b)

    # Sanity: both describe string(20).
    assert field(a, "name") == "string"
    assert field(a, "length") == 20
    assert field(b, "name") == "string"
    assert field(b, "length") == 20

    # Used as keys of one dict, they collapse to one key.
    d = {}
    d[a] = "first"
    d[b] = "second"
    assert len(d) == 1
    assert d[a] == "second"
    assert d[b] == "second"

    # Assigning a field of one raises an exception.
    with pytest.raises(Exception):
        a.length = 30

    # The value is unchanged after the failed assignment.
    assert field(a, "length") == 20
    assert a == b


def test_ac_type_010_assignment_of_name_field_also_raises():
    a = type_system.parse_type("VARCHAR( 20 )")
    with pytest.raises(Exception):
        a.name = "char"
    assert field(a, "name") == "string"
    if dataclasses.is_dataclass(a):
        with pytest.raises(dataclasses.FrozenInstanceError):
            a.length = 99