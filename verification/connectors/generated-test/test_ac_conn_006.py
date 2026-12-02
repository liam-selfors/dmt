# hotdocs-criterion: sha256:e22209902d234c3146a59284f3ca88413841d3c020280bd059bdc4fca87d2408
import importlib.util
import io
import json
import os
import sys
import types
from pathlib import Path
from types import SimpleNamespace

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


def _candidate_gen_dirs():
    seen = []
    starts = []
    try:
        starts.append(Path(os.path.abspath(connectors.__file__)))
    except Exception:
        pass
    try:
        starts.append(Path(connectors.__file__).resolve())
    except Exception:
        pass
    starts.append(Path(os.getcwd()))
    for start in starts:
        for p in [start] + list(start.parents):
            if p.name == "gen" and p.is_dir() and p not in seen:
                seen.append(p)
            g = p / "gen"
            if g.is_dir() and g not in seen:
                seen.append(g)
    return seen


def _dep_path(slug):
    module_name = slug.replace("-", "_")
    for gen in _candidate_gen_dirs():
        base = gen / slug
        flat = base / (module_name + ".py")
        if flat.is_file():
            return flat
        pkg = base / module_name / "__init__.py"
        if pkg.is_file():
            return pkg
    return None


def _load_dep_by_path(slug):
    module_name = slug.replace("-", "_")
    path = _dep_path(slug)
    if path is None:
        return None
    existing = sys.modules.get(module_name)
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file and os.path.realpath(existing_file) == os.path.realpath(str(path)):
            return existing
    return load_module(str(path), module_name)


def _is_logging_module(obj):
    return (
        isinstance(obj, types.ModuleType)
        and callable(getattr(obj, "configure", None))
        and callable(getattr(obj, "log", None))
        and callable(getattr(obj, "reset", None))
        and callable(getattr(obj, "invocation_id", None))
    )


def _duckdb_target():
    creds = {"path": ":memory:"}
    cls = None
    try:
        project_config = None
        for value in list(vars(connectors).values()):
            if isinstance(value, types.ModuleType) and hasattr(value, "TargetConfig") and hasattr(value, "load_target"):
                project_config = value
                break
        if project_config is None:
            mod = sys.modules.get("project_config")
            if mod is not None and hasattr(mod, "TargetConfig"):
                project_config = mod
        if project_config is None:
            project_config = _load_dep_by_path("project-config")
        if project_config is not None:
            cls = getattr(project_config, "TargetConfig", None)
    except Exception:
        cls = None
    kwargs = dict(
        profile_name="p",
        target_name="dev",
        type="duckdb",
        schema="main",
        database=None,
        threads=4,
        credentials=creds,
    )
    if cls is not None:
        try:
            return cls(**kwargs)
        except Exception:
            pass
    return SimpleNamespace(**kwargs)


def _find_logging_module():
    # Warm up: let connectors load its own dependencies.
    try:
        conn = connectors.connect(_duckdb_target())
        try:
            conn.query("SELECT 1")
        finally:
            conn.close()
    except Exception:
        pass
    for value in list(vars(connectors).values()):
        if _is_logging_module(value):
            return value
    mod = sys.modules.get("dmt_logging")
    if _is_logging_module(mod):
        return mod
    mod = _load_dep_by_path("dmt-logging")
    if _is_logging_module(mod):
        return mod
    pytest.fail("could not locate the dmt-logging module used by connectors")


@pytest.fixture
def dmt_logging():
    pytest.importorskip("duckdb")
    module = _find_logging_module()
    module.reset()
    yield module
    module.reset()


def _records(buf):
    out = []
    for line in buf.getvalue().splitlines():
        line = line.strip()
        if line:
            out.append(json.loads(line))
    return out


def test_ac_conn_006_sql_events_logged_at_debug(dmt_logging):
    buf = io.StringIO()
    dmt_logging.configure(fmt="json", level="debug", stream=buf)

    conn = connectors.connect(_duckdb_target())
    try:
        rows = conn.query("SELECT 42")
        assert len(rows) == 1
        with pytest.raises(connectors.QueryError):
            conn.execute("BROKEN")
    finally:
        conn.close()

    records = _records(buf)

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

    errors = [
        r for r in records
        if r.get("event") == "sql.error" and r.get("sql") == "BROKEN"
    ]
    assert errors, records
    for err in errors:
        assert err.get("level") == "debug"


def test_ac_conn_006_failure_not_logged_at_info(dmt_logging):
    buf = io.StringIO()
    dmt_logging.configure(fmt="json", level="info", stream=buf)

    conn = connectors.connect(_duckdb_target())
    try:
        with pytest.raises(connectors.QueryError) as excinfo:
            conn.execute("BROKEN")
    finally:
        conn.close()

    assert field(excinfo.value, "sql") == "BROKEN"
    assert buf.getvalue() == ""