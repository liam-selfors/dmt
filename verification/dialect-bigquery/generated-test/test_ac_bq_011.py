# hotdocs-criterion: sha256:67e7390b18786cb05f407fd1ce8e75b4a3fa1b65ddc659de25b91cf343cc3062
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


@pytest.fixture
def d():
    return dialect_bigquery.dialect()


@pytest.mark.parametrize("logical, expected", RENDER_CASES)
def test_render_type(d, logical, expected):
    assert d.render_type(logical) == expected


@pytest.mark.parametrize("physical, expected", LOGICAL_CASES)
def test_logical_type(d, physical, expected):
    assert d.logical_type(physical) == expected