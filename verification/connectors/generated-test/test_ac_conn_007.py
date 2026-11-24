# hotdocs-criterion: sha256:0aea95e5fed607ef7debc05d5dd1cef5d4501e722265f9b676d92ef870d82be3
import pytest

import connectors


def test_driver_for_snowflake():
    assert connectors.driver_for("snowflake") == "snowflake-connector-python"


def test_driver_for_fabric():
    assert connectors.driver_for("fabric") == "pyodbc"


def test_driver_for_oracle():
    assert connectors.driver_for("oracle") == "oracledb"


def test_driver_for_mysql_raises_value_error():
    with pytest.raises(ValueError):
        connectors.driver_for("mysql")


def test_driver_for_all_four_in_sequence():
    results = []
    for adapter_type in ["snowflake", "fabric", "oracle", "mysql"]:
        try:
            results.append(connectors.driver_for(adapter_type))
        except ValueError:
            results.append(ValueError)
    assert results == [
        "snowflake-connector-python",
        "pyodbc",
        "oracledb",
        ValueError,
    ]