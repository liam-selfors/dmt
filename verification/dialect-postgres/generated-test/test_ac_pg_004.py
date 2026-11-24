# hotdocs-criterion: sha256:1d81425e810ee3958478389c56ac98ebf02c7e47e3fa802f23c763b653b7cd81
import pytest

import dialect_postgres


def _canon(text):
    # Compare canonical logical type text, tolerant only of incidental whitespace.
    assert isinstance(text, str)
    return "".join(text.split())


CASES = [
    ("character varying(20)", "string(20)"),
    ("text", "string"),
    ("numeric(10,2)", "decimal(10,2)"),
    ("timestamp with time zone", "timestamp_tz"),
    ("bytea", "binary"),
    ("integer[]", "array<integer>"),
]


@pytest.mark.parametrize("physical,expected", CASES)
def test_logical_type_inverts_postgres_types(physical, expected):
    d = dialect_postgres.dialect()
    result = d.logical_type(physical)
    assert _canon(result) == _canon(expected)


def test_logical_type_all_results_in_order():
    d = dialect_postgres.dialect()
    results = [_canon(d.logical_type(p)) for p, _ in CASES]
    assert results == [_canon(e) for _, e in CASES]