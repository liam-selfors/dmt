# hotdocs-criterion: sha256:4baabc302da17c7f1bec2be02419b122fec65006d47a2c1916b7b59975cd6910
import os
import sys
import types
from dataclasses import dataclass, field as dc_field

import pytest

import connectors


@dataclass
class TargetConfig:
    profile_name: str
    target_name: str
    type: str
    schema: str
    database: object = None
    threads: int = 4
    credentials: dict = dc_field(default_factory=dict)


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def make_target(adapter_type, schema, credentials, database=None):
    return TargetConfig(
        profile_name="shop",
        target_name="dev",
        type=adapter_type,
        schema=schema,
        database=database,
        threads=4,
        credentials=credentials,
    )


def run_select_one(conn):
    try:
        rows = conn.query("SELECT 1 AS One")
    finally:
        conn.close()
    return rows


def normalize(rows):
    out = []
    for row in rows:
        out.append(dict(row) if not isinstance(row, dict) else row)
    return out


def test_duckdb_connect_and_query():
    target = make_target("duckdb", "main", {"path": ":memory:"})
    conn = connectors.connect(target)
    assert field(conn, "adapter_type") == "duckdb"
    rows = normalize(run_select_one(conn))
    assert rows == [{"one": 1}]


def test_postgres_connect_and_query():
    dsn = os.environ.get("DMT_TEST_POSTGRES_DSN")
    if not dsn:
        pytest.skip("DMT_TEST_POSTGRES_DSN is not set")
    target = make_target("postgres", "public", {"dsn": dsn})
    conn = connectors.connect(target)
    assert field(conn, "adapter_type") == "postgres"
    rows = normalize(run_select_one(conn))
    assert rows == [{"one": 1}]


def _fake_snowflake_modules():
    pkg = types.ModuleType("snowflake")
    pkg.__path__ = []
    connector = types.ModuleType("snowflake.connector")

    def connect(*args, **kwargs):
        raise AssertionError("fake snowflake.connector.connect must not be called")

    connector.connect = connect
    pkg.connector = connector
    return pkg, connector


def test_snowflake_missing_account_names_key(monkeypatch):
    pkg, connector = _fake_snowflake_modules()
    monkeypatch.setitem(sys.modules, "snowflake", pkg)
    monkeypatch.setitem(sys.modules, "snowflake.connector", connector)
    target = make_target("snowflake", "PUBLIC", {"user": "u"})
    with pytest.raises(connectors.ConnectionFailed) as excinfo:
        connectors.connect(target)
    assert "account" in str(excinfo.value)


def test_snowflake_driver_not_importable(monkeypatch):
    monkeypatch.setitem(sys.modules, "snowflake", None)
    monkeypatch.setitem(sys.modules, "snowflake.connector", None)
    target = make_target(
        "snowflake",
        "PUBLIC",
        {"account": "acct", "user": "u", "password": "p"},
    )
    with pytest.raises(connectors.ConnectionFailed) as excinfo:
        connectors.connect(target)
    assert (
        "install snowflake-connector-python to use the snowflake adapter"
        in str(excinfo.value)
    )