# hotdocs-criterion: sha256:07ef592e38fb497eac3b9e1be349f2791a877c82abada722176e31516a245deb
import type_system


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def assert_scalar(t, name, length, precision, scale):
    assert field(t, "name") == name
    assert field(t, "length") == length
    assert field(t, "precision") == precision
    assert field(t, "scale") == scale


def test_ac_type_001_parse_type_forms():
    assert_scalar(type_system.parse_type("STRING ( 20 )"), "string", 20, None, None)
    assert_scalar(type_system.parse_type("decimal(18,2)"), "decimal", None, 18, 2)
    assert_scalar(type_system.parse_type("decimal(10)"), "decimal", None, 10, 0)
    assert_scalar(type_system.parse_type("decimal"), "decimal", None, 38, 0)
    assert_scalar(type_system.parse_type("char"), "char", 1, None, None)

    arr = type_system.parse_type("array<integer>")
    assert field(arr, "name") == "array"
    elem = field(arr, "element")
    assert elem is not None
    assert field(elem, "name") == "integer"
    assert field(elem, "length") is None
    assert field(elem, "precision") is None
    assert field(elem, "scale") is None

    st = type_system.parse_type("struct<Id: bigint, tags: array<string>>")
    assert field(st, "name") == "struct"
    fields = list(field(st, "fields"))
    assert len(fields) == 2

    n0, t0 = fields[0]
    assert n0 == "Id"
    assert field(t0, "name") == "bigint"

    n1, t1 = fields[1]
    assert n1 == "tags"
    assert field(t1, "name") == "array"
    e1 = field(t1, "element")
    assert field(e1, "name") == "string"
    assert field(e1, "length") is None