# hotdocs-criterion: sha256:a1de1c4f29831e323679666aaebae8ead05a7faa16c01b30285deb502e14757b
"""AC-DUCK-003: DuckDB-reported data types normalize to the rendered physical
type, and read back as the original logical type (string lengths dropped,
char(3) read as string)."""

import pytest

import dialect_duckdb

duckdb = pytest.importorskip("duckdb")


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
    if t.startswith("string("):
        return "string"
    if t.startswith("char("):
        return "string"
    return t


def compact(text):
    return "".join(str(text).split())


@pytest.fixture(scope="module")
def reported_types():
    d = dialect_duckdb.dialect()
    con = duckdb.connect(":memory:")
    try:
        cols = []
        for i, t in enumerate(TYPES):
            cols.append("c" + str(i) + " " + d.render_type(t))
        con.execute("CREATE TABLE t_types (" + ", ".join(cols) + ")")
        rows = con.execute(
            "SELECT column_name, data_type FROM information_schema.columns "
            "WHERE table_name = 't_types' ORDER BY ordinal_position"
        ).fetchall()
    finally:
        con.close()
    assert len(rows) == len(TYPES)
    result = {}
    for i, t in enumerate(TYPES):
        name, data_type = rows[i]
        assert name == "c" + str(i)
        result[t] = data_type
    return result


@pytest.mark.parametrize("t", TYPES)
def test_normalize_physical_matches_reported_type(t, reported_types):
    d = dialect_duckdb.dialect()
    data_type = reported_types[t]
    rendered = d.render_type(t)
    assert d.normalize_physical(data_type) == d.normalize_physical(rendered), (
        "type " + repr(t) + ": reported " + repr(data_type)
        + " vs rendered " + repr(rendered)
    )


@pytest.mark.parametrize("t", TYPES)
def test_logical_type_of_reported_type(t, reported_types):
    d = dialect_duckdb.dialect()
    data_type = reported_types[t]
    got = d.logical_type(data_type)
    assert compact(got) == compact(expected_logical(t)), (
        "type " + repr(t) + ": reported " + repr(data_type)
        + " read back as " + repr(got)
    )