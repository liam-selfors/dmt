# hotdocs-criterion: sha256:b88fbf153261239b220c89a0634ecc8bd4460a3c3913a7fcc94c2129acd00310
import dataclasses

import pytest

import type_system


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def test_equal_canonical_types_are_equal_hashable_and_immutable():
    a = type_system.parse_type("VARCHAR( 20 )")
    b = type_system.parse_type("string(20)")

    # Sanity: both parse to the canonical bounded string type.
    assert field(a, "name") == "string"
    assert field(a, "length") == 20
    assert field(b, "name") == "string"
    assert field(b, "length") == 20

    # They compare equal and hash equally.
    assert a == b
    assert hash(a) == hash(b)

    # Used as keys of one dict, they collapse to a single key.
    d = {}
    d[a] = "first"
    d[b] = "second"
    assert len(d) == 1
    assert d[a] == "second"
    assert d[b] == "second"

    # Assigning a field of one raises an exception (immutable).
    with pytest.raises(Exception):
        a.length = 30
    with pytest.raises(Exception):
        b.name = "char"

    # Values are unchanged after the failed assignments.
    assert field(a, "length") == 20
    assert field(b, "name") == "string"
    assert a == b


def test_assignment_raises_frozen_instance_error_for_dataclass():
    a = type_system.parse_type("VARCHAR( 20 )")
    if dataclasses.is_dataclass(a):
        with pytest.raises(dataclasses.FrozenInstanceError):
            a.length = 99
    else:
        with pytest.raises(Exception):
            a.length = 99
    assert field(a, "length") == 20