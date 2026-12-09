# hotdocs-criterion: sha256:44e44a751999f566a96ee1ddc2daf96ab3c0a95e00cd545d5480cd143d09d93c
import type_system


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _check_scalar(t, name, length, precision, scale):
    assert field(t, "name") == name
    assert field(t, "length") == length
    assert field(t, "precision") == precision
    assert field(t, "scale") == scale
    assert field(t, "element") is None
    assert field(t, "fields") is None


def test_ac_type_001_parse_type_forms():
    _check_scalar(type_system.parse_type("STRING ( 20 )"), "string", 20, None, None)
    _check_scalar(type_system.parse_type("decimal(18,2)"), "decimal", None, 18, 2)
    _check_scalar(type_system.parse_type("decimal(10)"), "decimal", None, 10, 0)
    _check_scalar(type_system.parse_type("decimal"), "decimal", None, 38, 0)
    _check_scalar(type_system.parse_type("char"), "char", 1, None, None)

    arr = type_system.parse_type("array<integer>")
    assert field(arr, "name") == "array"
    assert field(arr, "length") is None
    assert field(arr, "precision") is None
    assert field(arr, "scale") is None
    assert field(arr, "fields") is None
    elem = field(arr, "element")
    assert elem is not None
    _check_scalar(elem, "integer", None, None, None)

    st = type_system.parse_type("struct<Id: bigint, tags: array<string>>")
    assert field(st, "name") == "struct"
    assert field(st, "length") is None
    assert field(st, "precision") is None
    assert field(st, "scale") is None
    assert field(st, "element") is None
    fields = field(st, "fields")
    assert isinstance(fields, tuple)
    assert len(fields) == 2

    name0, type0 = fields[0]
    assert name0 == "Id"
    _check_scalar(type0, "bigint", None, None, None)

    name1, type1 = fields[1]
    assert name1 == "tags"
    assert field(type1, "name") == "array"
    assert field(type1, "fields") is None
    inner = field(type1, "element")
    assert inner is not None
    _check_scalar(inner, "string", None, None, None)