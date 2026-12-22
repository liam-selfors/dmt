# hotdocs-criterion: sha256:0d7b4e0d9da7094a265d5fc5e4355eb89cff8f05c9ee2dc8ba27547e6ac7ff7f
"""AC-DUCK-009 (covers R-DUCK-004): DuckDB logical_type maps normalized
physical text to dmt logical types."""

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


def test_all_results_in_order(duck):
    results = [duck.logical_type(physical) for physical, _ in CASES]
    assert results == [expected for _, expected in CASES]