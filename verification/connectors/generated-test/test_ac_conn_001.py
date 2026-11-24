# hotdocs-criterion: sha256:7af056c008e678ea5c7aa2190b5502915fbcce31ebf269fc4fc452408360bd1b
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


def _project_config():
    gen = next(p for p in Path(connectors.__file__).resolve().parents if p.name == "gen")
    base = gen / "project-config"
    flat = base / "project_config.py"
    path = flat if flat.is_file() else base / "project_config" / "__init__.py"
    existing = sys.modules.get("project_config")
    if existing is not None and getattr(existing, "__file__", None):
        try:
            if Path(existing.__file__).resolve() == path.resolve():
                return existing
        except OSError:
            pass
    return load_module(str(path), "project_config")


def make_target(adapter_type, credentials, schema="main", database=None):
    pc = _project_config()
    return pc.TargetConfig(
        profile_name="test",
        target_name="dev",
        type=adapter_type,
        schema=schema,
        database=database,
        threads=4,
        credentials=credentials,
    )


def _run_select_one(target):
    conn = connectors.connect(target)
    try:
        return conn.query("SELECT 1 AS One")
    finally:
        conn.close()


def test_duckdb_select_one():
    pytest.importorskip("duckdb")
    target = make_target("duckdb", {"path": ":memory:"})
    rows = _run_select_one(target)
    assert rows == [{"one": 1}]


def test_postgres_select_one():
    dsn = os.environ.get("DMT_TEST_POSTGRES_DSN")
    if not dsn:
        pytest.skip("DMT_TEST_POSTGRES_DSN is not set")
    pytest.importorskip("psycopg")
    target = make_target("postgres", {"dsn": dsn}, schema="public")
    rows = _run_select_one(target)
    assert rows == [{"one": 1}]


def test_snowflake_missing_account_key(monkeypatch):
    # Make the driver importable so the missing-key check is what fails.
    def _fake_connect(*args, **kwargs):
        raise AssertionError("driver connect must not be called with a missing key")

    snowflake_pkg = types.ModuleType("snowflake")
    snowflake_pkg.__path__ = []
    connector_mod = types.ModuleType("snowflake.connector")
    connector_mod.connect = _fake_connect
    snowflake_pkg.connector = connector_mod
    monkeypatch.setitem(sys.modules, "snowflake", snowflake_pkg)
    monkeypatch.setitem(sys.modules, "snowflake.connector", connector_mod)

    target = make_target("snowflake", {"user": "u"}, schema="PUBLIC")
    with pytest.raises(connectors.ConnectionFailed) as excinfo:
        connectors.connect(target)
    assert "account" in str(excinfo.value)


def test_snowflake_driver_not_importable(monkeypatch):
    monkeypatch.setitem(sys.modules, "snowflake", None)
    monkeypatch.setitem(sys.modules, "snowflake.connector", None)

    target = make_target(
        "snowflake",
        {
            "account": "acct",
            "user": "u",
            "password": "p",
            "role": "r",
            "warehouse": "wh",
            "database": "DB",
        },
        schema="PUBLIC",
        database="DB",
    )
    with pytest.raises(connectors.ConnectionFailed) as excinfo:
        connectors.connect(target)
    assert (
        "install snowflake-connector-python to use the snowflake adapter"
        in str(excinfo.value)
    )