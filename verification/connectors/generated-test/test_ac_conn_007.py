# hotdocs-criterion: sha256:7f1842669f96ee26f6e04616f30b3665e078b017a551157de380be92ecfc0b73
import pytest

import connectors


def test_ac_conn_007_driver_for_known_and_unknown_adapters():
    assert connectors.driver_for("snowflake") == "snowflake-connector-python"
    assert connectors.driver_for("fabric") == "pyodbc"
    assert connectors.driver_for("oracle") == "oracledb"
    with pytest.raises(ValueError):
        connectors.driver_for("mysql")