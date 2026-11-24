# hotdocs-criterion: sha256:ed464163a8d2ec02900555467b91e1b13ad200ec9caf8810193fced9c6df9733
import pytest

import type_system


CASES = [
    (" ARRAY< Struct<a : Int , b: VARCHAR(5)> > ", "array<struct<a:integer,b:string(5)>>"),
    ("decimal(9)", "decimal(9,0)"),
    ("Timestamp_NTZ", "timestamp"),
]


@pytest.mark.parametrize("text,expected", CASES)
def test_format_type_canonical(text, expected):
    result = type_system.format_type(type_system.parse_type(text))
    assert result == expected


@pytest.mark.parametrize("text,expected", CASES)
def test_format_type_round_trip_stable(text, expected):
    first = type_system.format_type(type_system.parse_type(text))
    second = type_system.format_type(type_system.parse_type(first))
    assert second == first
    assert second == expected