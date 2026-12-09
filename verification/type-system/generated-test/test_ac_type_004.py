# hotdocs-criterion: sha256:490bcc2e94dbd94cdbbde5078d3968eb18226e5e2c3634d0f3b5dba08ec482b8
import pytest

import type_system


CASES = [
    (" ARRAY< Struct<a : Int , b: VARCHAR(5)> > ", "array<struct<a:integer,b:string(5)>>"),
    ("decimal(9)", "decimal(9,0)"),
    ("Timestamp_NTZ", "timestamp"),
]


@pytest.mark.parametrize("text,expected", CASES)
def test_ac_type_004_canonical_format(text, expected):
    result = type_system.format_type(type_system.parse_type(text))
    assert result == expected


@pytest.mark.parametrize("text,expected", CASES)
def test_ac_type_004_format_is_fixed_point(text, expected):
    first = type_system.format_type(type_system.parse_type(text))
    second = type_system.format_type(type_system.parse_type(first))
    assert second == first
    assert second == expected