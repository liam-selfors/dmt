# hotdocs-criterion: sha256:92a892fd81ad0aa2aefd0862d52661e06677126db4e74617d9a22db83fec48aa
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


@pytest.mark.parametrize("physical, expected", CASES)
def test_logical_type_mapping(duck, physical, expected):
    assert duck.logical_type(physical) == expected


def test_logical_type_all_results_in_order(duck):
    results = [duck.logical_type(physical) for physical, _ in CASES]
    assert results == [expected for _, expected in CASES]