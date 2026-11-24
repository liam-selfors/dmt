# hotdocs-criterion: sha256:899491148e714e5004bb97e1cbb4aa7bc3e813d54233af98774e3c760c960548
import importlib.util
import os
import sys
import types
from dataclasses import dataclass, field as dc_field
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


@dataclass
class _FallbackTargetConfig:
    profile_name: str
    target_name: str
    type: str
    schema: str
    database: object = None
    threads: int = 4
    credentials: dict = dc_field(default_factory=dict)


def _target_config_class():
    try:
        gen = next(
            p for p in Path(connectors.__file__).resolve().parents if p.name == "gen"
        )
    except StopIteration:
        return _FallbackTargetConfig
    base = gen / "project-config"
    flat = base / "project_config.py"
    pkg = base / "project_config" / "__init__.py"
    path = flat if flat.is_file() else pkg
    if not path.is_file():
        return _FallbackTargetConfig
    module = load_module(str(path), "project_config")
    return getattr(module, "TargetConfig", _FallbackTargetConfig)


TargetConfig = _target_config_class()


def make_target(adapter_type, schema, credentials, database=None):
    return TargetConfig(
        profile_name="p",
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
    target = make_target("duckdb", "main", {"path": ":memory:"})
    rows = _run_select_one(target)
    assert [dict(r) for r in rows] == [{"one": 1}]


def test_postgres_select_one():
    dsn = os.environ.get("DMT_TEST_POSTGRES_DSN")
    if not dsn:
        pytest.skip("DMT_TEST_POSTGRES_DSN is unset")
    target = make_target("postgres", "public", {"dsn": dsn})
    rows = _run_select_one(target)
    assert [dict(r) for r in rows] == [{"one": 1}]


def _fail_connect(*args, **kwargs):
    raise AssertionError("snowflake.connector.connect must not be called")


def test_snowflake_missing_account_names_key(monkeypatch):
    fake_pkg = types.ModuleType("snowflake")
    fake_pkg.__path__ = []
    fake_connector = types.ModuleType("snowflake.connector")
    fake_connector.connect = _fail_connect
    fake_pkg.connector = fake_connector
    monkeypatch.setitem(sys.modules, "snowflake", fake_pkg)
    monkeypatch.setitem(sys.modules, "snowflake.connector", fake_connector)

    target = make_target("snowflake", "public", {"user": "u"})
    with pytest.raises(connectors.ConnectionFailed) as excinfo:
        connectors.connect(target)
    assert "account" in str(excinfo.value)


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
    assert (
        "install snowflake-connector-python to use the snowflake adapter"
        in str(excinfo.value)
    )