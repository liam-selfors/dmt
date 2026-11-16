import pytest

import type_system


CASES = [
    ("varchar(20)", "string(20)"),
    ("NUMBER(12,4)", "decimal(12,4)"),
    ("int64", "bigint"),
    ("double", "float64"),
    ("timestamptz", "timestamp_tz"),
    ("jsonb", "json"),
    ("varbinary(16)", "binary(16)"),
    ("nchar(3)", "char(3)"),
]


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


@pytest.mark.parametrize("text,expected", CASES)
def test_alias_parses_to_canonical_and_formats(text, expected):
    parsed = type_system.parse_type(text)
    assert type_system.format_type(parsed) == expected


def test_all_aliases_in_order():
    outputs = [type_system.format_type(type_system.parse_type(t)) for t, _ in CASES]
    assert outputs == [e for _, e in CASES]


def test_parsed_fields_match_canonical():
    s = type_system.parse_type("varchar(20)")
    assert field(s, "name") == "string"
    assert field(s, "length") == 20

    d = type_system.parse_type("NUMBER(12,4)")
    assert field(d, "name") == "decimal"
    assert field(d, "precision") == 12
    assert field(d, "scale") == 4

    assert field(type_system.parse_type("int64"), "name") == "bigint"
    assert field(type_system.parse_type("double"), "name") == "float64"
    assert field(type_system.parse_type("timestamptz"), "name") == "timestamp_tz"
    assert field(type_system.parse_type("jsonb"), "name") == "json"

    b = type_system.parse_type("varbinary(16)")
    assert field(b, "name") == "binary"
    assert field(b, "length") == 16

    c = type_system.parse_type("nchar(3)")
    assert field(c, "name") == "char"
    assert field(c, "length") == 3