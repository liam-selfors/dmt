import pytest

import type_system


CASES = [
    (" ARRAY< Struct<a : Int , b: VARCHAR(5)> > ", "array<struct<a:integer,b:string(5)>>"),
    ("decimal(9)", "decimal(9,0)"),
    ("Timestamp_NTZ", "timestamp"),
]


@pytest.mark.parametrize("text,expected", CASES)
def test_format_type_returns_canonical_text(text, expected):
    result = type_system.format_type(type_system.parse_type(text))
    assert isinstance(result, str)
    assert result == expected


@pytest.mark.parametrize("text,expected", CASES)
def test_format_of_parse_of_canonical_text_is_unchanged(text, expected):
    first = type_system.format_type(type_system.parse_type(text))
    second = type_system.format_type(type_system.parse_type(first))
    assert second == first
    assert second == expected