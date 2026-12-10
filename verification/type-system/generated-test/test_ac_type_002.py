# hotdocs-criterion: sha256:d8507f753fec3c2112f3e45f2ce464cd0088172fd4fa92404625876f01b1cb3f
"""AC-TYPE-002: parse_type accepts aliases and format_type renders canonical text.

Covers: R-TYPE-002
"""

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
def test_alias_round_trips_to_canonical_text(text, expected):
    parsed = type_system.parse_type(text)
    assert type_system.format_type(parsed) == expected


def test_all_outputs_in_order():
    outputs = [
        type_system.format_type(type_system.parse_type(text)) for text, _ in CASES
    ]
    assert outputs == [
        "string(20)",
        "decimal(12,4)",
        "bigint",
        "float64",
        "timestamp_tz",
        "json",
        "binary(16)",
        "char(3)",
    ]


@pytest.mark.parametrize(
    "text,name,length,precision,scale",
    [
        ("varchar(20)", "string", 20, None, None),
        ("NUMBER(12,4)", "decimal", None, 12, 4),
        ("int64", "bigint", None, None, None),
        ("double", "float64", None, None, None),
        ("timestamptz", "timestamp_tz", None, None, None),
        ("jsonb", "json", None, None, None),
        ("varbinary(16)", "binary", 16, None, None),
        ("nchar(3)", "char", 3, None, None),
    ],
)
def test_parsed_fields_are_canonical(text, name, length, precision, scale):
    parsed = type_system.parse_type(text)
    assert field(parsed, "name") == name
    assert field(parsed, "length") == length
    assert field(parsed, "precision") == precision
    assert field(parsed, "scale") == scale
    assert field(parsed, "element") is None
    assert field(parsed, "fields") is None