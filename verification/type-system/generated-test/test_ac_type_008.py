# hotdocs-criterion: sha256:c047dc0a70fd845aea4e0c73e384bd87fe300d1b998f26767e9f088c13ac20fb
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
def test_classify_change_pair(old_text, new_text, expected):
    old = type_system.parse_type(old_text)
    new = type_system.parse_type(new_text)
    result = type_system.classify_change(old, new)
    assert result == expected, (old_text, new_text, result)


def test_classify_change_results_in_order():
    results = [
        type_system.classify_change(
            type_system.parse_type(old_text), type_system.parse_type(new_text)
        )
        for old_text, new_text, _ in PAIRS
    ]
    assert results == ["widening", "widening", "narrowing", "narrowing", "widening"]