# hotdocs-criterion: sha256:d7565fe4fefa221ee3b96473a2b8068ce49f30ddb349fcd78328d80e8224e6ed
import dialect_duckdb


INPUTS = [
    "CAST('x' AS VARCHAR)",
    "'x'",
    "0",
    "CAST(-1.5 AS DECIMAL(2,1))",
    "now()",
    "CURRENT_TIMESTAMP",
    "current_date",
    "true",
    None,
    "('a)b')",
    "(1)::INTEGER",
    "CAST((2) AS INTEGER)",
    "'x'::VARCHAR",
    "((0))",
    "'it''s'",
]

EXPECTED = [
    "'x'",
    "'x'",
    "0",
    "-1.5",
    "current_timestamp",
    "current_timestamp",
    "current_date",
    "true",
    None,
    "'a)b'",
    "1",
    "2",
    "'x'",
    "0",
    "'it''s'",
]


def test_ac_duck_006_normalize_default():
    d = dialect_duckdb.dialect()
    results = [d.normalize_default(raw) for raw in INPUTS]
    for raw, got, want in zip(INPUTS, results, EXPECTED):
        assert got == want, "normalize_default(" + repr(raw) + ") = " + repr(got) + ", expected " + repr(want)
    assert results == EXPECTED