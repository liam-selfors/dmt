# hotdocs-criterion: sha256:c076296c0936e675940f616afc7c0b81182bff49b1ef4d8bc1400ad341a59096
"""AC-PG-004: logical_type inverts render_type on PostgreSQL physical type text.

Covers: R-PG-004
"""

import pytest

import dialect_postgres


CASES = [
    ("character varying(20)", "string(20)"),
    ("text", "string"),
    ("numeric(10,2)", "decimal(10,2)"),
    ("timestamp with time zone", "timestamp_tz"),
    ("bytea", "binary"),
    ("integer[]", "array<integer>"),
]


@pytest.fixture
def pg():
    return dialect_postgres.dialect()


@pytest.mark.parametrize("physical, expected", CASES)
def test_logical_type_maps_postgres_physical_text(pg, physical, expected):
    assert pg.logical_type(physical) == expected


def test_logical_type_all_results_in_order(pg):
    results = [pg.logical_type(physical) for physical, _ in CASES]
    assert results == [expected for _, expected in CASES]