import dataclasses

import pytest

import type_system


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def test_equivalent_parsed_types_are_equal_hashable_and_immutable():
    a = type_system.parse_type("VARCHAR( 20 )")
    b = type_system.parse_type("string(20)")

    # They compare equal and hash equally.
    assert a == b
    assert hash(a) == hash(b)

    # Sanity: canonical form is string with length 20.
    assert field(a, "name") == "string"
    assert field(a, "length") == 20
    assert field(b, "name") == "string"
    assert field(b, "length") == 20

    # Usable as dict keys: one key results.
    d = {}
    d[a] = "first"
    d[b] = "second"
    assert len(d) == 1
    assert d[a] == "second"
    assert d[b] == "second"

    # Assigning a field raises.
    with pytest.raises(Exception):
        a.length = 30
    with pytest.raises(Exception):
        b.name = "char"

    # Values unchanged after attempted assignment.
    assert field(a, "length") == 20
    assert field(b, "name") == "string"
    assert a == b
    assert len(d) == 1


def test_frozen_dataclass_assignment_raises_frozen_instance_error():
    a = type_system.parse_type("VARCHAR( 20 )")
    if dataclasses.is_dataclass(a):
        with pytest.raises(dataclasses.FrozenInstanceError):
            a.length = 99
    else:
        with pytest.raises(Exception):
            a.length = 99