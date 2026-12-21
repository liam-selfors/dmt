# hotdocs-criterion: sha256:91721b15cc71253563c76ece527f40c64fc962deed06242c9a966d7bd75a1d7c
import pytest

import connectors


@pytest.mark.parametrize(
    "adapter_type, expected",
    [
        ("postgres", "psycopg[binary]"),
        ("snowflake", "snowflake-connector-python"),
        ("fabric", "pyodbc"),
        ("oracle", "oracledb"),
    ],
)
def test_driver_for_known_adapters(adapter_type, expected):
    assert connectors.driver_for(adapter_type) == expected


def test_driver_for_unknown_adapter_raises_value_error():
    with pytest.raises(ValueError):
        connectors.driver_for("mysql")


def test_driver_for_all_listed_results_together():
    results = []
    for adapter_type in ["postgres", "snowflake", "fabric", "oracle", "mysql"]:
        try:
            results.append(connectors.driver_for(adapter_type))
        except ValueError:
            results.append(ValueError)
    assert results == [
        "psycopg[binary]",
        "snowflake-connector-python",
        "pyodbc",
        "oracledb",
        ValueError,
    ]