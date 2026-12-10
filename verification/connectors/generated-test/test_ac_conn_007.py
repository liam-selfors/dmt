# hotdocs-criterion: sha256:9e351ab78917c963570fbdefc651b4dda9d78c71b016e8ebff0802866be4bbc2
import pytest

import connectors


def test_driver_for_snowflake_returns_snowflake_connector_python():
    assert connectors.driver_for("snowflake") == "snowflake-connector-python"


def test_driver_for_fabric_returns_pyodbc():
    assert connectors.driver_for("fabric") == "pyodbc"


def test_driver_for_oracle_returns_oracledb():
    assert connectors.driver_for("oracle") == "oracledb"


def test_driver_for_mysql_raises_value_error():
    with pytest.raises(ValueError):
        connectors.driver_for("mysql")


def test_driver_for_all_four_in_sequence():
    results = []
    for adapter_type in ("snowflake", "fabric", "oracle", "mysql"):
        try:
            results.append(connectors.driver_for(adapter_type))
        except ValueError:
            results.append(ValueError)
    assert results == ["snowflake-connector-python", "pyodbc", "oracledb", ValueError]