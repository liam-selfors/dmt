# hotdocs-criterion: sha256:bb12c715ddbf36d7005fc8a2ac5e2afb21b72cb879b331b4415a46370515d2f4
"""AC-CONN-007: driver_for returns the pip package of each adapter's driver.

Covers: R-CONN-007
"""

import pytest

import connectors


def test_ac_conn_007_snowflake_driver():
    assert connectors.driver_for("snowflake") == "snowflake-connector-python"


def test_ac_conn_007_fabric_driver():
    assert connectors.driver_for("fabric") == "pyodbc"


def test_ac_conn_007_oracle_driver():
    assert connectors.driver_for("oracle") == "oracledb"


def test_ac_conn_007_mysql_raises_value_error():
    with pytest.raises(ValueError):
        connectors.driver_for("mysql")


def test_ac_conn_007_all_results_together():
    results = [
        connectors.driver_for("snowflake"),
        connectors.driver_for("fabric"),
        connectors.driver_for("oracle"),
    ]
    assert results == ["snowflake-connector-python", "pyodbc", "oracledb"]
    with pytest.raises(ValueError):
        connectors.driver_for("mysql")