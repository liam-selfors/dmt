# hotdocs-criterion: sha256:ffabb01a4bbe6be059edb8c306ed72b4527a422177b9d89cb348eb0ce2a845bb
import importlib.util
import io
import json
import os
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


def _gen_dir():
    return next(p for p in Path(connectors.__file__).resolve().parents if p.name == "gen")


def _dep_path(slug):
    base = _gen_dir() / slug
    module_name = slug.replace("-", "_")
    flat = base / (module_name + ".py")
    if flat.is_file():
        return flat
    return base / module_name / "__init__.py"


def _shared(slug):
    module_name = slug.replace("-", "_")
    path = _dep_path(slug).resolve()
    existing = sys.modules.get(module_name)
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file and Path(existing_file).resolve() == path:
            return existing
    return load_module(str(path), module_name)


def test_ac_conn_006_sql_run_and_sql_error_logged():
    pytest.importorskip("duckdb")

    tool_root = _gen_dir().parent
    dmt_logging = _shared("dmt-logging")
    project_config = _shared("project-config")

    target = project_config.TargetConfig(
        profile_name="p",
        target_name="dev",
        type="duckdb",
        schema="main",
        database=None,
        threads=4,
        credentials={"path": ":memory:"},
    )

    buf = io.StringIO()
    dmt_logging.reset()
    try:
        dmt_logging.configure(fmt="json", level="debug", stream=buf)

        conn = connectors.connect(target, repo_root=str(tool_root))
        try:
            rows = conn.query("SELECT 42")
            assert len(rows) == 1
            with pytest.raises(connectors.QueryError):
                conn.execute("BROKEN")
        finally:
            conn.close()

        lines = [ln for ln in buf.getvalue().splitlines() if ln.strip()]
        records = [json.loads(ln) for ln in lines]

        runs = [
            r for r in records
            if r.get("event") == "sql.run" and r.get("sql") == "SELECT 42"
        ]
        assert runs, "no sql.run event for SELECT 42 in: " + repr(records)
        run = runs[0]
        assert run.get("level") == "debug"
        assert run.get("adapter") == "duckdb"
        assert "duration_ms" in run
        assert isinstance(run["duration_ms"], int)
        assert not isinstance(run["duration_ms"], bool)

        errors = [r for r in records if r.get("event") == "sql.error"]
        assert errors, "no sql.error event in: " + repr(records)
        assert any(r.get("level") == "warn" for r in errors)
    finally:
        dmt_logging.reset()