# hotdocs-criterion: sha256:75db32cee54867417765239d0dbbeb7d59c9d841e3dc6e64407f3ed01b8ac41e
import dataclasses

import pytest

import type_system


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def test_ac_type_010_equal_hashable_immutable():
    a = type_system.parse_type("VARCHAR( 20 )")
    b = type_system.parse_type("string(20)")

    # They compare equal and hash equally.
    assert a == b
    assert hash(a) == hash(b)
    assert field(a, "name") == "string"
    assert field(a, "length") == 20

    # Used as keys of one dict, the dict has one key.
    d = {}
    d[a] = "first"
    d[b] = "second"
    assert len(d) == 1
    assert d[a] == "second"
    assert d[b] == "second"

    # Assigning a field of one raises an exception.
    with pytest.raises(Exception):
        a.length = 30
    with pytest.raises(Exception):
        b.name = "integer"

    # The values are unchanged after the attempted assignments.
    assert field(a, "length") == 20
    assert field(b, "name") == "string"
    assert a == b


def test_ac_type_010_frozen_dataclass_assignment_error():
    a = type_system.parse_type("VARCHAR( 20 )")
    with pytest.raises(dataclasses.FrozenInstanceError):
        a.length = 21