# hotdocs-criterion: sha256:28700a2493579997eceeb33a8d4dbbade365aa6c0652fb94578f200fc86ad616
import pytest

import type_system


CASES = [
    (" ARRAY< Struct<a : Int , b: VARCHAR(5)> > ", "array<struct<a:integer,b:string(5)>>"),
    ("decimal(9)", "decimal(9,0)"),
    ("Timestamp_NTZ", "timestamp"),
]


@pytest.mark.parametrize("text,expected", CASES)
def test_format_type_canonical_text(text, expected):
    result = type_system.format_type(type_system.parse_type(text))
    assert result == expected


@pytest.mark.parametrize("text,expected", CASES)
def test_format_type_round_trip_is_stable(text, expected):
    first = type_system.format_type(type_system.parse_type(text))
    second = type_system.format_type(type_system.parse_type(first))
    assert second == first
    assert second == expected