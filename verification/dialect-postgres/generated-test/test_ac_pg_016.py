# hotdocs-criterion: sha256:f0b5e3941a4c7a0f1c4bff0b75576f327804b12c51ff2ceebafd456876d2b772
"""AC-PG-016: fold_identifier lower-cases names as PostgreSQL stores unquoted identifiers.

Covers: R-PG-012
"""

import pytest

import dialect_postgres


@pytest.fixture
def pg_dialect():
    return dialect_postgres.dialect(quoting=False)


@pytest.mark.parametrize(
    "name, expected",
    [
        ("Customer", "customer"),
        ("customer", "customer"),
        ("Order_Items", "order_items"),
    ],
)
def test_ac_pg_016_fold_identifier_lower_cases(pg_dialect, name, expected):
    assert pg_dialect.fold_identifier(name) == expected


def test_ac_pg_016_fold_identifier_all_three_in_order(pg_dialect):
    results = [
        pg_dialect.fold_identifier(n) for n in ("Customer", "customer", "Order_Items")
    ]
    assert results == ["customer", "customer", "order_items"]