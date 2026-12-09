# hotdocs-criterion: sha256:3d46b8b7e5b39aa634570b94848f208d992e62dbd1c82334310c20db4935457c
"""AC-CONN-001: connect opens duckdb/postgres connections; snowflake key and driver errors."""

import importlib.util
import os
import sys
import types
from pathlib import Path

import pytest

import connectors


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _project_config():
    gen = next(p for p in Path(connectors.__file__).resolve().parents if p.name == "gen")
    base = gen / "project-config"
    flat = base / "project_config.py"
    path = flat if flat.is_file() else base / "project_config" / "__init__.py"
    existing = sys.modules.get("project_config")
    if existing is not None and getattr(existing, "__file__", None):
        if Path(existing.__file__).resolve() == path.resolve():
            return existing
    return load_module(str(path), "project_config")


def make_target(adapter_type, schema, credentials, database=None):
    pc = _project_config()
    return pc.TargetConfig(
        profile_name="p",
        target_name="dev",
        type=adapter_type,
        schema=schema,
        database=database,
        threads=4,
        credentials=dict(credentials),
    )


def _rows_lower(rows):
    out = []
    for row in rows:
        out.append({str(k).lower(): v for k, v in dict(row).items()})
    return out


def test_duckdb_select_one():
    pytest.importorskip("duckdb")
    target = make_target("duckdb", "main", {"path": ":memory:"})
    conn = connectors.connect(target)
    try:
        rows = conn.query("SELECT 1 AS One")
        assert rows == [{"one": 1}]
    finally:
        conn.close()


def test_postgres_select_one():
    dsn = os.environ.get("DMT_TEST_POSTGRES_DSN")
    if not dsn:
        pytest.skip("DMT_TEST_POSTGRES_DSN is not set")
    pytest.importorskip("psycopg")
    target = make_target("postgres", "public", {"dsn": dsn})
    conn = connectors.connect(target)
    try:
        rows = conn.query("SELECT 1 AS One")
        assert rows == [{"one": 1}]
    finally:
        conn.close()


def test_snowflake_missing_account_names_key(monkeypatch, tmp_path):
    log_path = tmp_path / "snowflake_calls.log"

    fake_snowflake = types.ModuleType("snowflake")
    fake_connector = types.ModuleType("snowflake.connector")

    def fake_connect(**kwargs):
        with open(str(log_path), "a") as fh:
            fh.write("connect\n")
        raise RuntimeError("driver must not be called when a required key is missing")

    fake_connector.connect = fake_connect
    fake_snowflake.connector = fake_connector
    monkeypatch.setitem(sys.modules, "snowflake", fake_snowflake)
    monkeypatch.setitem(sys.modules, "snowflake.connector", fake_connector)

    target = make_target("snowflake", "public", {"user": "u"})
    with pytest.raises(connectors.ConnectionFailed) as excinfo:
        connectors.connect(target)
    assert "account" in str(excinfo.value)
    assert not log_path.exists()


def test_snowflake_driver_not_importable(monkeypatch):
    monkeypatch.setitem(sys.modules, "snowflake", None)
    monkeypatch.setitem(sys.modules, "snowflake.connector", None)

    target = make_target(
        "snowflake",
        "public",
        {"account": "acct", "user": "u", "password": "pw"},
    )
    with pytest.raises(connectors.ConnectionFailed) as excinfo:
        connectors.connect(target)
    assert "install snowflake-connector-python to use the snowflake adapter" in str(excinfo.value)