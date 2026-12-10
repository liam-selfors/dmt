# hotdocs-criterion: sha256:306eee907fee33bbd1b30506563c57dd8a76366cfa9f0acc07083cb4cedfb423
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
class _LocalTargetConfig:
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


def _duckdb_target():
    cls = _target_config_class()
    return cls(
        profile_name="p",
        target_name="dev",
        type="duckdb",
        schema="main",
        database=None,
        threads=4,
        credentials={"path": ":memory:"},
    )


def test_ac_conn_004_query_lowercases_keys_and_execute_raises_query_error(tmp_path):
    pytest.importorskip("duckdb")
    target = _duckdb_target()
    conn = connectors.connect(target, repo_root=str(tmp_path))
    try:
        rows = conn.query("SELECT 1 AS A, 'x' AS b")
        assert isinstance(rows, list)
        assert [dict(r) for r in rows] == [{"a": 1, "b": "x"}]

        with pytest.raises(connectors.QueryError) as excinfo:
            conn.execute("SELEC 1")
        assert field(excinfo.value, "sql") == "SELEC 1"
        message = field(excinfo.value, "message")
        assert isinstance(message, str)
        assert message != ""
    finally:
        conn.close()