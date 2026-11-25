# hotdocs-criterion: sha256:56463555faf32c8da88ceeaa0afc004aea8ff897a7a0348d13ba4a6b18872b98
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
    module_name = slug.replace("-", "_")
    base = _gen_dir() / slug
    flat = base / (module_name + ".py")
    if flat.is_file():
        return flat
    return base / module_name / "__init__.py"


def _shared_dep(slug):
    module_name = slug.replace("-", "_")
    path = _dep_path(slug).resolve()
    existing = sys.modules.get(module_name)
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file and Path(existing_file).resolve() == path:
            return existing
    return load_module(str(path), module_name)


def _make_target():
    project_config = _shared_dep("project-config")
    return project_config.TargetConfig(
        "p",
        "dev",
        "duckdb",
        "main",
        None,
        4,
        {"path": ":memory:"},
    )


def _records(buffer):
    out = []
    for line in buffer.getvalue().splitlines():
        line = line.strip()
        if line:
            out.append(json.loads(line))
    return out


def test_ac_conn_006_sql_run_and_sql_error_debug_events():
    pytest.importorskip("duckdb")
    dmt_logging = _shared_dep("dmt-logging")
    target = _make_target()

    try:
        dmt_logging.reset()
        buffer = io.StringIO()
        dmt_logging.configure(fmt="json", level="debug", stream=buffer)

        conn = connectors.connect(target)
        try:
            conn.query("SELECT 42")
            with pytest.raises(connectors.QueryError):
                conn.execute("BROKEN")
        finally:
            conn.close()

        records = _records(buffer)

        runs = [
            r for r in records
            if r.get("event") == "sql.run"
            and r.get("adapter") == "duckdb"
            and r.get("sql") == "SELECT 42"
        ]
        assert runs, records
        run = runs[0]
        assert run.get("level") == "debug"
        assert isinstance(run.get("duration_ms"), int)
        assert not isinstance(run.get("duration_ms"), bool)
        assert run["duration_ms"] >= 0

        errors = [
            r for r in records
            if r.get("event") == "sql.error" and r.get("sql") == "BROKEN"
        ]
        assert errors, records
        assert errors[0].get("level") == "debug"

        # No sql.error event is logged above debug.
        for r in records:
            if r.get("event") == "sql.error":
                assert r.get("level") == "debug"

        # At level info, a failure still raises and nothing is written.
        dmt_logging.reset()
        conn2 = connectors.connect(target)
        try:
            buffer2 = io.StringIO()
            dmt_logging.configure(fmt="json", level="info", stream=buffer2)
            with pytest.raises(connectors.QueryError) as excinfo:
                conn2.execute("BROKEN")
            assert field(excinfo.value, "sql") == "BROKEN"
        finally:
            conn2.close()
        assert buffer2.getvalue() == ""
    finally:
        dmt_logging.reset()