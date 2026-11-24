# hotdocs-criterion: sha256:fc6b28693229190595de55746a156c734f43f4a84565f85fa4320491060da0db
import pytest

import type_system


PAIRS = [
    ("array<smallint>", "array<integer>", "widening"),
    ("struct<a:integer>", "struct<a:bigint,b:string>", "widening"),
    ("struct<a:integer,b:string>", "struct<a:integer>", "narrowing"),
    ("struct<a:integer>", "struct<A:string>", "narrowing"),
    ("binary(8)", "binary", "widening"),
]


@pytest.mark.parametrize("old_text,new_text,expected", PAIRS)
def test_ac_type_008_each_pair(old_text, new_text, expected):
    old = type_system.parse_type(old_text)
    new = type_system.parse_type(new_text)
    assert type_system.classify_change(old, new) == expected


def test_ac_type_008_sequence():
    results = [
        type_system.classify_change(
            type_system.parse_type(old_text), type_system.parse_type(new_text)
        )
        for old_text, new_text, _ in PAIRS
    ]
    assert results == ["widening", "widening", "narrowing", "narrowing", "widening"]