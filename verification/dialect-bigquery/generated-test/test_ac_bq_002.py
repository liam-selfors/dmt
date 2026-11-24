# hotdocs-criterion: sha256:ac3a6520d7682d6412c2c4c6132e6eb219672ed15c936a0c1baca8587f74b3fc
import pytest

import dialect_bigquery


CASES = [
    ("integer", "INT64"),
    ("decimal(10,2)", "NUMERIC(10,2)"),
    ("decimal(40,10)", "BIGNUMERIC(40,10)"),
    ("decimal(20,12)", "BIGNUMERIC(20,12)"),
    ("timestamp", "DATETIME"),
    ("timestamp_tz", "TIMESTAMP"),
    ("uuid", "STRING(36)"),
    ("array<string(5)>", "ARRAY<STRING(5)>"),
    ("struct<a:integer,b:boolean>", "STRUCT<a INT64, b BOOL>"),
]


@pytest.fixture
def d():
    return dialect_bigquery.dialect()


@pytest.mark.parametrize("logical,expected", CASES)
def test_render_type(d, logical, expected):
    assert d.render_type(logical) == expected


def _compact(text):
    return "".join(str(text).split())


def test_logical_type_of_normalized_numeric(d):
    normalized = d.normalize_physical("NUMERIC(10, 2)")
    result = d.logical_type(normalized)
    assert _compact(result) == "decimal(10,2)"