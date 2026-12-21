# hotdocs-criterion: sha256:50cba181c506b22afbf0bcdae403966accfe77dc17fac4eba8d29c7ea3749e60
"""AC-CONN-004: query returns lower-cased dict rows; a driver error raises QueryError with sql."""

import dataclasses
import importlib.util
import sys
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


@dataclasses.dataclass
class _FallbackTargetConfig:
    profile_name: str
    target_name: str
    type: str
    schema: str
    database: object
    threads: int
    credentials: dict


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
    existing = sys.modules.get("project_config")
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file and Path(existing_file).resolve() == path.resolve():
            return getattr(existing, "TargetConfig", _FallbackTargetConfig)
    module = load_module(str(path), "project_config")
    return getattr(module, "TargetConfig", _FallbackTargetConfig)


def _duckdb_target():
    cls = _target_config_class()
    return cls(
        profile_name="shop",
        target_name="dev",
        type="duckdb",
        schema="main",
        database=None,
        threads=4,
        credentials={"path": ":memory:"},
    )


def test_ac_conn_004_query_rows_and_query_error():
    conn = connectors.connect(_duckdb_target())
    try:
        rows = conn.query("SELECT 1 AS A, 'x' AS b")
        assert rows == [{"a": 1, "b": "x"}]

        with pytest.raises(connectors.QueryError) as excinfo:
            conn.execute("SELEC 1")
        err = excinfo.value
        assert field(err, "sql") == "SELEC 1"
        message = field(err, "message")
        assert isinstance(message, str)
        assert message != ""
    finally:
        conn.close()