# hotdocs-criterion: sha256:6d384a3987361904748fded4a10e71feb8b32cbc752cd6c71888bef667c62383
import pytest

import type_system


CASES = [
    (" ARRAY< Struct<a : Int , b: VARCHAR(5)> > ", "array<struct<a:integer,b:string(5)>>"),
    ("decimal(9)", "decimal(9,0)"),
    ("Timestamp_NTZ", "timestamp"),
]


@pytest.mark.parametrize("text,expected", CASES)
def test_format_parse_canonical(text, expected):
    result = type_system.format_type(type_system.parse_type(text))
    assert result == expected


@pytest.mark.parametrize("text,expected", CASES)
def test_format_parse_of_canonical_is_unchanged(text, expected):
    result = type_system.format_type(type_system.parse_type(text))
    again = type_system.format_type(type_system.parse_type(result))
    assert again == result
    assert again == expected