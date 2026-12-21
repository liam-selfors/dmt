# hotdocs-criterion: sha256:8e7dd3fb14f0dfdd5e832f26308bb952d160d5008b8558d78a925ad9f42338c0
import pytest

import dialect_bigquery


RENDER_CASES = [
    ("string", "STRING"),
    ("string(20)", "STRING(20)"),
    ("char(3)", "STRING(3)"),
    ("smallint", "INT64"),
    ("bigint", "INT64"),
    ("float32", "FLOAT64"),
    ("float64", "FLOAT64"),
    ("boolean", "BOOL"),
    ("date", "DATE"),
    ("time", "TIME"),
    ("binary", "BYTES"),
    ("binary(16)", "BYTES(16)"),
    ("json", "JSON"),
    ("geography", "GEOGRAPHY"),
]

LOGICAL_CASES = [
    ("INT64", "bigint"),
    ("FLOAT64", "float64"),
    ("BOOL", "boolean"),
    ("NUMERIC", "decimal(38,9)"),
    ("STRING", "string"),
    ("STRING(20)", "string(20)"),
    ("DATETIME", "timestamp"),
    ("TIMESTAMP", "timestamp_tz"),
    ("BYTES", "binary"),
    ("BYTES(16)", "binary(16)"),
]


@pytest.fixture(scope="module")
def d():
    return dialect_bigquery.dialect()


@pytest.mark.parametrize("logical, physical", RENDER_CASES)
def test_ac_bq_011_render_type(d, logical, physical):
    assert d.render_type(logical) == physical


@pytest.mark.parametrize("physical, logical", LOGICAL_CASES)
def test_ac_bq_011_logical_type(d, physical, logical):
    assert d.logical_type(physical) == logical