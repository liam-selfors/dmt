# hotdocs-criterion: sha256:c6375a5805172ab93c03952608882bb93227ff9fb7efb2dc180831a8fc7422e6
"""AC-DUCK-009: DuckDB logical_type maps normalized physical text (R-DUCK-004)."""

import pytest

import dialect_duckdb


CASES = [
    ("VARCHAR", "string"),
    ("BLOB", "binary"),
    ("DOUBLE", "float64"),
    ("FLOAT", "float32"),
    ("TIMESTAMP WITH TIME ZONE", "timestamp_tz"),
    ("INTEGER[]", "array<integer>"),
    ('STRUCT(a INTEGER, "Order" VARCHAR)', "struct<a:integer,Order:string>"),
    ('STRUCT("a""b" INTEGER)', 'struct<a"b:integer>'),
    ("HUGEINT", "decimal(38,0)"),
    ("UBIGINT", "decimal(20,0)"),
    ("UINTEGER", "bigint"),
    ("TINYINT", "smallint"),
    ("DECIMAL(10,2)", "decimal(10,2)"),
]


@pytest.fixture(scope="module")
def duck():
    return dialect_duckdb.dialect()


@pytest.mark.parametrize("physical,expected", CASES, ids=[c[0] for c in CASES])
def test_logical_type_mapping(duck, physical, expected):
    assert duck.logical_type(physical) == expected


def test_logical_type_all_results_in_order(duck):
    inputs = [c[0] for c in CASES]
    expected = [c[1] for c in CASES]
    assert [duck.logical_type(t) for t in inputs] == expected