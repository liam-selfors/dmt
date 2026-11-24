# hotdocs-criterion: sha256:c4069f5159bc9fdf512f03ae3f09e59c5aa0d0670829dd63be05c4dfc654e3f6
import pytest

import connectors


def test_ac_conn_007_driver_for_returns_pip_package_or_raises():
    assert connectors.driver_for("snowflake") == "snowflake-connector-python"
    assert connectors.driver_for("fabric") == "pyodbc"
    assert connectors.driver_for("oracle") == "oracledb"
    with pytest.raises(ValueError):
        connectors.driver_for("mysql")