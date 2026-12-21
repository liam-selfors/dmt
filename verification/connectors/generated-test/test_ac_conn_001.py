# hotdocs-criterion: sha256:415e349eed0eb9cdf67777a4265b6195de9a51bed9dc80a19d33a1d97e60a56d
"""AC-CONN-001: connect opens duckdb/postgres connections from TargetConfig
credentials, reports missing keys by name, and reports missing drivers with
an install hint (R-CONN-001)."""

import dataclasses
import importlib.util
import os
import sys
import types
from pathlib import Path

import pytest

import connectors


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


@dataclasses.dataclass
class _LocalTargetConfig:
    profile_name: str
    target_name: str
    type: str
    schema: str
    database: object
    threads: int
    credentials: dict


def _target_config_class():
    """Use the real project_config TargetConfig when its file is reachable,
    else a local dataclass with the same documented fields in order."""
    try:
        gen = next(
            p for p in Path(connectors.__file__).resolve().parents if p.name == "gen"
        )
    except StopIteration:
        return _LocalTargetConfig
    base = gen / "project-config"
    flat = base / "project_config.py"
    pkg = base / "project_config" / "__init__.py"
    path = flat if flat.is_file() else pkg
    if not path.is_file():
        return _LocalTargetConfig
    existing = sys.modules.get("project_config")
    if existing is not None and getattr(existing, "__file__", None):
        try:
            if Path(existing.__file__).resolve() == path.resolve():
                return getattr(existing, "TargetConfig", _LocalTargetConfig)
        except OSError:
            pass
    try:
        module = load_module(str(path), "project_config")
    except Exception:
        return _LocalTargetConfig
    return getattr(module, "TargetConfig", _LocalTargetConfig)


def make_target(adapter_type, schema, credentials, database=None):
    cls = _target_config_class()
    return cls(
        profile_name="test",
        target_name="dev",
        type=adapter_type,
        schema=schema,
        database=database,
        threads=4,
        credentials=dict(credentials),
    )


def _postgres_dsn():
    for name in ("DMT_TEST_POSTGRES_DSN", "VAR_DMT_TEST_POSTGRES_DSN",
                 "VAR-DMT-TEST-POSTGRES-DSN"):
        value = os.environ.get(name)
        if value:
            return value
    return None


def test_duckdb_select_one_returns_lowercased_row():
    target = make_target("duckdb", "main", {"path": ":memory:"})
    conn = connectors.connect(target)
    try:
        rows = conn.query("SELECT 1 AS One")
    finally:
        conn.close()
    assert list(rows) == [{"one": 1}]


def test_postgres_select_one_returns_lowercased_row():
    dsn = _postgres_dsn()
    if not dsn:
        pytest.skip("DMT_TEST_POSTGRES_DSN is not set")
    target = make_target("postgres", "public", {"dsn": dsn})
    conn = connectors.connect(target)
    try:
        rows = conn.query("SELECT 1 AS One")
    finally:
        conn.close()
    assert list(rows) == [{"one": 1}]


def _install_fake_snowflake(monkeypatch, log_path):
    """Make snowflake.connector importable with a connect that only records
    calls, so a missing-key check is reached regardless of what is installed."""
    snowflake_pkg = types.ModuleType("snowflake")
    snowflake_pkg.__path__ = []
    connector = types.ModuleType("snowflake.connector")

    def fake_connect(*args, **kwargs):
        with open(log_path, "a") as fh:
            fh.write("connect\n")
        raise RuntimeError("fake snowflake connect must not be reached")

    connector.connect = fake_connect
    snowflake_pkg.connector = connector
    monkeypatch.setitem(sys.modules, "snowflake", snowflake_pkg)
    monkeypatch.setitem(sys.modules, "snowflake.connector", connector)


def test_snowflake_missing_account_names_the_key(monkeypatch, tmp_path):
    log_path = tmp_path / "snowflake_calls.log"
    _install_fake_snowflake(monkeypatch, str(log_path))
    target = make_target("snowflake", "public", {"user": "u"})
    with pytest.raises(connectors.ConnectionFailed) as excinfo:
        connectors.connect(target)
    assert "account" in str(excinfo.value)
    # The driver was never asked to connect with incomplete credentials.
    assert not log_path.exists() or log_path.read_text() == ""


def test_snowflake_driver_not_importable_gives_install_hint(monkeypatch):
    # A None entry in sys.modules makes `import snowflake.connector` raise
    # ImportError, simulating the driver package being absent.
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
        connectors.connect(target)
    assert (
        "install snowflake-connector-python to use the snowflake adapter"
        in str(excinfo.value)
    )