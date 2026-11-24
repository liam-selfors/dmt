# hotdocs-criterion: sha256:edac7260c2de3fc18e1e81e93424acdc9a3eb1e1d36c173a0d2c3a0a3c2af64f
import pytest

import dialect_snowflake


@pytest.fixture(scope="module")
def d():
    return dialect_snowflake.dialect()


RENDER_CASES = [
    ("integer", "NUMBER(38,0)"),
    ("decimal(10,2)", "NUMBER(10,2)"),
    ("float32", "FLOAT"),
    ("timestamp", "TIMESTAMP_NTZ"),
    ("json", "VARIANT"),
    ("uuid", "VARCHAR(36)"),
    ("array<integer>", "ARRAY"),
    ("struct<a:integer>", "OBJECT"),
]

NORMALIZE_CASES = [
    ("TEXT", "VARCHAR(16777216)"),
    ("NUMBER", "NUMBER(38,0)"),
    ("TIMESTAMP_NTZ(9)", "TIMESTAMP_NTZ"),
    ("DOUBLE", "FLOAT"),
]

LOGICAL_CASES = [
    ("NUMBER(38,0)", "bigint"),
    ("VARCHAR(16777216)", "string"),
    ("TIMESTAMP_LTZ", "timestamp_tz"),
    ("OBJECT", "json"),
]

ROUND_TRIP_TYPES = [
    "string",
    "string(10)",
    "char(3)",
    "bigint",
    "decimal(10,2)",
    "float64",
    "boolean",
    "date",
    "time",
    "timestamp",
    "timestamp_tz",
    "binary",
    "json",
    "geography",
]


@pytest.mark.parametrize("logical,expected", RENDER_CASES)
def test_render_type(d, logical, expected):
    assert d.render_type(logical) == expected


@pytest.mark.parametrize("physical,expected", NORMALIZE_CASES)
def test_normalize_physical(d, physical, expected):
    assert d.normalize_physical(physical) == expected


@pytest.mark.parametrize("physical,expected", LOGICAL_CASES)
def test_logical_type(d, physical, expected):
    assert d.logical_type(physical) == expected


@pytest.mark.parametrize("logical", ROUND_TRIP_TYPES)
def test_round_trip(d, logical):
    rendered = d.render_type(logical)
    normalized = d.normalize_physical(rendered)
    assert d.logical_type(normalized) == logical