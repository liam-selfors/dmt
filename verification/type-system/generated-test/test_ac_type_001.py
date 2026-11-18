# hotdocs-criterion: sha256:0b5091446593ddc7c0ae5b3dff2bc152dfd26ce1f7c4611fb81dbb07feeb71ee
import pytest

import type_system


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _scalar_parts(t):
    return (
        field(t, "name"),
        field(t, "length"),
        field(t, "precision"),
        field(t, "scale"),
    )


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
    assert _scalar_parts(t) == expected
    assert field(t, "element") is None
    assert field(t, "fields") is None


def test_array_of_integer():
    t = type_system.parse_type("array<integer>")
    assert field(t, "name") == "array"
    assert field(t, "length") is None
    assert field(t, "precision") is None
    assert field(t, "scale") is None
    assert field(t, "fields") is None
    element = field(t, "element")
    assert element is not None
    assert field(element, "name") == "integer"
    assert field(element, "length") is None
    assert field(element, "precision") is None
    assert field(element, "scale") is None
    assert field(element, "element") is None
    assert field(element, "fields") is None


def test_struct_fields_in_declared_order_with_case_kept():
    t = type_system.parse_type("struct<Id: bigint, tags: array<string>>")
    assert field(t, "name") == "struct"
    assert field(t, "length") is None
    assert field(t, "precision") is None
    assert field(t, "scale") is None
    assert field(t, "element") is None

    fields = field(t, "fields")
    assert fields is not None
    pairs = list(fields)
    assert len(pairs) == 2

    first_name, first_type = tuple(pairs[0])
    assert first_name == "Id"
    assert field(first_type, "name") == "bigint"
    assert field(first_type, "element") is None
    assert field(first_type, "fields") is None

    second_name, second_type = tuple(pairs[1])
    assert second_name == "tags"
    assert field(second_type, "name") == "array"
    assert field(second_type, "fields") is None
    inner = field(second_type, "element")
    assert inner is not None
    assert field(inner, "name") == "string"
    assert field(inner, "length") is None
    assert field(inner, "element") is None
    assert field(inner, "fields") is None