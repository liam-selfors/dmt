# hotdocs-criterion: sha256:47a1a42bfab8dead302728c1b469cc3066c0fd7356654300e36a97040a556087
import dataclasses

import pytest

import type_system


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def test_ac_type_010_equal_hashable_immutable():
    a = type_system.parse_type("VARCHAR( 20 )")
    b = type_system.parse_type("string(20)")

    # Same canonical form
    assert field(a, "name") == "string"
    assert field(a, "length") == 20
    assert field(b, "name") == "string"
    assert field(b, "length") == 20

    # Equal and hash equally
    assert a == b
    assert hash(a) == hash(b)

    # Usable as dict keys: one key
    d = {}
    d[a] = "first"
    d[b] = "second"
    assert len(d) == 1
    assert d[a] == "second"
    assert d[b] == "second"

    # Immutable: assigning a field raises
    with pytest.raises(Exception):
        a.length = 30
    with pytest.raises(Exception):
        b.name = "char"

    # Values unchanged after failed assignments
    assert field(a, "length") == 20
    assert field(b, "name") == "string"
    assert a == b


def test_ac_type_010_frozen_dataclass_error_type():
    a = type_system.parse_type("VARCHAR( 20 )")
    if dataclasses.is_dataclass(a):
        with pytest.raises(dataclasses.FrozenInstanceError):
            a.length = 99