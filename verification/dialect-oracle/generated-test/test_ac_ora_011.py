# hotdocs-criterion: sha256:611943e4c31b298c17bc2f5e090c111d4e146decad1acb413e229501e78eec89
"""AC-ORA-011 (covers R-ORA-009): with quoting off, fold_identifier returns
the name in upper case, as Oracle stores an unquoted identifier."""

import pytest

import dialect_oracle


@pytest.fixture
def oracle_dialect():
    return dialect_oracle.dialect(quoting=False)


@pytest.mark.parametrize(
    "name, expected",
    [
        ("Customer", "CUSTOMER"),
        ("CUSTOMER", "CUSTOMER"),
        ("Order_Items", "ORDER_ITEMS"),
    ],
)
def test_fold_identifier_upper_cases_name(oracle_dialect, name, expected):
    assert oracle_dialect.fold_identifier(name) == expected


def test_fold_identifier_all_three_in_order(oracle_dialect):
    results = [
        oracle_dialect.fold_identifier(n)
        for n in ("Customer", "CUSTOMER", "Order_Items")
    ]
    assert results == ["CUSTOMER", "CUSTOMER", "ORDER_ITEMS"]