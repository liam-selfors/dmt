import type_system

import pytest


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def pair_parts(pair):
    if isinstance(pair, dict):
        return pair["name"], pair["type"] if "type" in pair else pair["value"]
    seq = tuple(pair)
    assert len(seq) == 2
    return seq[0], seq[1]


def assert_scalar(t, name, length, precision, scale):
    assert field(t, "name") == name
    assert field(t, "length") == length
    assert field(t, "precision") == precision
    assert field(t, "scale") == scale
    assert field(t, "element") is None
    assert field(t, "fields") is None


@pytest.mark.parametrize(
    "text, expected",
    [
        ("STRING ( 20 )", ("string", 20, None, None)),
        ("decimal(18,2)", ("decimal", None, 18, 2)),
        ("decimal(10)", ("decimal", None, 10, 0)),
        ("decimal", ("decimal", None, 38, 0)),
        ("char", ("char", 1, None, None)),
    ],
)
def test_scalar_parameter_forms(text, expected):
    t = type_system.parse_type(text)
    assert_scalar(t, *expected)


def test_array_of_integer():
    t = type_system.parse_type("array<integer>")
    assert field(t, "name") == "array"
    assert field(t, "length") is None
    assert field(t, "precision") is None
    assert field(t, "scale") is None
    assert field(t, "fields") is None
    elem = field(t, "element")
    assert elem is not None
    assert_scalar(elem, "integer", None, None, None)


def test_struct_fields_in_order_with_case_kept():
    t = type_system.parse_type("struct<Id: bigint, tags: array<string>>")
    assert field(t, "name") == "struct"
    assert field(t, "length") is None
    assert field(t, "precision") is None
    assert field(t, "scale") is None
    assert field(t, "element") is None

    fields = field(t, "fields")
    assert fields is not None
    fields = list(fields)
    assert len(fields) == 2

    n0, t0 = pair_parts(fields[0])
    assert n0 == "Id"
    assert_scalar(t0, "bigint", None, None, None)

    n1, t1 = pair_parts(fields[1])
    assert n1 == "tags"
    assert field(t1, "name") == "array"
    assert field(t1, "fields") is None
    e1 = field(t1, "element")
    assert e1 is not None
    assert_scalar(e1, "string", None, None, None)