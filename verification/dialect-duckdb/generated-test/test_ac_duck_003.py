# hotdocs-criterion: sha256:13bf15d91b258ab5860ab35e98ccf53534ed9c6955906fedc29dfc3bd86fb299
"""AC-DUCK-003: normalize_physical / logical_type round-trip against DuckDB's
information_schema.columns data_type for every type render_type supports."""

import duckdb
import pytest

import dialect_duckdb


TYPES = [
    "string",
    "string(20)",
    "char(3)",
    "smallint",
    "integer",
    "bigint",
    "decimal(12,4)",
    "float32",
    "float64",
    "boolean",
    "date",
    "time",
    "timestamp",
    "timestamp_tz",
    "binary",
    "json",
    "uuid",
    "array<bigint>",
    "struct<a:integer>",
]


def expected_logical(t):
    if t == "string(20)":
        return "string"
    if t == "char(3)":
        return "string"
    return t


def canon(text):
    return "".join(str(text).split()).lower()


@pytest.fixture(scope="module")
def setup():
    d = dialect_duckdb.dialect()
    con = duckdb.connect(":memory:")
    cols = []
    for i, t in enumerate(TYPES):
        cols.append("c" + str(i) + " " + d.render_type(t))
    con.execute("CREATE TABLE t (" + ", ".join(cols) + ")")
    rows = con.execute(
        "SELECT column_name, data_type FROM information_schema.columns "
        "WHERE table_name = 't' ORDER BY ordinal_position"
    ).fetchall()
    con.close()
    reported = {name: data_type for name, data_type in rows}
    return d, reported


@pytest.mark.parametrize("index,t", list(enumerate(TYPES)), ids=TYPES)
def test_normalize_physical_matches_reported(setup, index, t):
    d, reported = setup
    col = "c" + str(index)
    assert col in reported, "column " + col + " missing from information_schema"
    data_type = reported[col]
    assert d.normalize_physical(data_type) == d.normalize_physical(d.render_type(t)), (
        t, data_type, d.render_type(t)
    )


@pytest.mark.parametrize("index,t", list(enumerate(TYPES)), ids=TYPES)
def test_logical_type_of_reported(setup, index, t):
    d, reported = setup
    col = "c" + str(index)
    assert col in reported, "column " + col + " missing from information_schema"
    data_type = reported[col]
    got = d.logical_type(data_type)
    assert canon(got) == canon(expected_logical(t)), (t, data_type, got)