# hotdocs-criterion: sha256:45f8d85807ab73c97b2abc543c4d36d025f8bedf2ea6b785b66abf72027cff5a
import type_system


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def scalar_shape(t):
    return (
        field(t, "name"),
        field(t, "length"),
        field(t, "precision"),
        field(t, "scale"),
    )


def test_ac_type_001_parse_type_forms():
    s = type_system.parse_type("STRING ( 20 )")
    assert scalar_shape(s) == ("string", 20, None, None)

    d1 = type_system.parse_type("decimal(18,2)")
    assert scalar_shape(d1) == ("decimal", None, 18, 2)

    d2 = type_system.parse_type("decimal(10)")
    assert scalar_shape(d2) == ("decimal", None, 10, 0)

    d3 = type_system.parse_type("decimal")
    assert scalar_shape(d3) == ("decimal", None, 38, 0)

    c = type_system.parse_type("char")
    assert scalar_shape(c) == ("char", 1, None, None)

    a = type_system.parse_type("array<integer>")
    assert field(a, "name") == "array"
    elem = field(a, "element")
    assert elem is not None
    assert field(elem, "name") == "integer"

    st = type_system.parse_type("struct<Id: bigint, tags: array<string>>")
    assert field(st, "name") == "struct"
    fields = field(st, "fields")
    assert fields is not None
    fields = list(fields)
    assert len(fields) == 2

    name0, type0 = fields[0][0], fields[0][1]
    assert name0 == "Id"
    assert field(type0, "name") == "bigint"

    name1, type1 = fields[1][0], fields[1][1]
    assert name1 == "tags"
    assert field(type1, "name") == "array"
    inner = field(type1, "element")
    assert inner is not None
    assert field(inner, "name") == "string"
    assert field(inner, "length") is None