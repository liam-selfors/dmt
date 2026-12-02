# hotdocs-criterion: sha256:90fb45e0e16cb3b558e0458c973155fbbd1b42e69b73e5a807362c32b04142f9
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


def _target_config_class():
    gen = next(
        (p for p in Path(connectors.__file__).resolve().parents if p.name == "gen"),
        None,
    )
    if gen is not None:
        base = gen / "project-config"
        flat = base / "project_config.py"
        pkg = base / "project_config" / "__init__.py"
        path = flat if flat.is_file() else (pkg if pkg.is_file() else None)
        if path is not None:
            existing = sys.modules.get("project_config")
            if existing is not None and getattr(existing, "__file__", None):
                try:
                    if Path(existing.__file__).resolve() == path.resolve():
                        return existing.TargetConfig
                except OSError:
                    pass
            module = load_module(str(path), "project_config")
            return module.TargetConfig
    return None


def make_target(adapter_type, schema, credentials, database=None):
    cls = _target_config_class()
    kwargs = dict(
        profile_name="test",
        target_name="dev",
        type=adapter_type,
        schema=schema,
        database=database,
        threads=4,
        credentials=credentials,
    )
    if cls is not None:
        return cls(**kwargs)
    return types.SimpleNamespace(**kwargs)


def _close(conn):
    try:
        conn.close()
    except Exception:
        pass


def _postgres_dsn():
    for name in ("DMT_TEST_POSTGRES_DSN", "VAR_DMT_TEST_POSTGRES_DSN"):
        value = os.environ.get(name)
        if value:
            return value
    return None


def test_duckdb_connect_and_query():
    target = make_target("duckdb", "main", {"path": ":memory:"})
    conn = connectors.connect(target)
    try:
        rows = conn.query("SELECT 1 AS One")
        rows = [dict(r) if not isinstance(r, dict) else r for r in rows]
        assert rows == [{"one": 1}]
    finally:
        _close(conn)


def test_postgres_connect_and_query():
    dsn = _postgres_dsn()
    if not dsn:
        pytest.skip("DMT_TEST_POSTGRES_DSN is unset")
    target = make_target("postgres", "public", {"dsn": dsn})
    conn = connectors.connect(target)
    try:
        rows = conn.query("SELECT 1 AS One")
        rows = [dict(r) if not isinstance(r, dict) else r for r in rows]
        assert rows == [{"one": 1}]
    finally:
        _close(conn)


def _install_fake_snowflake(monkeypatch):
    snowflake_pkg = types.ModuleType("snowflake")
    snowflake_pkg.__path__ = []
    connector = types.ModuleType("snowflake.connector")

    class _FakeRaw:
        def cursor(self):
            raise AssertionError("fake snowflake connection must not be used")

        def autocommit(self, value):
            pass

        def close(self):
            pass

    def connect(**kwargs):
        return _FakeRaw()

    connector.connect = connect
    snowflake_pkg.connector = connector
    monkeypatch.setitem(sys.modules, "snowflake", snowflake_pkg)
    monkeypatch.setitem(sys.modules, "snowflake.connector", connector)


def test_snowflake_missing_account_raises_naming_key(monkeypatch):
    _install_fake_snowflake(monkeypatch)
    target = make_target("snowflake", "public", {"user": "u"})
    with pytest.raises(connectors.ConnectionFailed) as excinfo:
        conn = connectors.connect(target)
        _close(conn)
    assert "account" in str(excinfo.value)


def test_snowflake_driver_not_importable(monkeypatch):
    monkeypatch.setitem(sys.modules, "snowflake", None)
    monkeypatch.setitem(sys.modules, "snowflake.connector", None)
    target = make_target(
        "snowflake",
        "public",
        {
            "account": "acct",
            "user": "u",
            "password": "p",
            "role": "r",
            "warehouse": "wh",
            "database": "db",
        },
        database="db",
    )
    with pytest.raises(connectors.ConnectionFailed) as excinfo:
        conn = connectors.connect(target)
        _close(conn)
    assert (
        "install snowflake-connector-python to use the snowflake adapter"
        in str(excinfo.value)
    )