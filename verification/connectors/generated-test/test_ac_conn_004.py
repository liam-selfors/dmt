# hotdocs-criterion: sha256:5955b5ba88977849af6fffcc1f6685c3faddd14229d4ecf7c779af42b1ac60e1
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


def _project_config_module():
    existing = sys.modules.get("project_config")
    if existing is not None and hasattr(existing, "TargetConfig"):
        return existing
    gen = next(p for p in Path(connectors.__file__).resolve().parents if p.name == "gen")
    base = gen / "project-config"
    flat = base / "project_config.py"
    path = flat if flat.is_file() else base / "project_config" / "__init__.py"
    return load_module(str(path), "project_config")


def _duckdb_target():
    pc = _project_config_module()
    return pc.TargetConfig(
        profile_name="p",
        target_name="dev",
        type="duckdb",
        schema="main",
        database=None,
        threads=4,
        credentials={"path": ":memory:"},
    )


def test_ac_conn_004_query_returns_lowercased_dicts_and_execute_raises_query_error(tmp_path):
    target = _duckdb_target()
    conn = connectors.connect(target, repo_root=str(tmp_path))
    with conn:
        rows = conn.query("SELECT 1 AS A, 'x' AS b")
        assert isinstance(rows, list)
        assert len(rows) == 1
        assert dict(rows[0]) == {"a": 1, "b": "x"}

        with pytest.raises(connectors.QueryError) as excinfo:
            conn.execute("SELEC 1")
        assert field(excinfo.value, "sql") == "SELEC 1"
        message = field(excinfo.value, "message")
        assert isinstance(message, str)
        assert message != ""