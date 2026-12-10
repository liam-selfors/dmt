# hotdocs-criterion: sha256:faba374d19edd661043f06a33a2a3a87dd645965b995f1af694eb1c9f03717af
import importlib.util
import io
import json
import sys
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


def _gen_dir():
    return next(p for p in Path(connectors.__file__).resolve().parents if p.name == "gen")


def _dep_path(slug):
    base = _gen_dir() / slug
    module_name = slug.replace("-", "_")
    flat = base / (module_name + ".py")
    if flat.is_file():
        return flat
    return base / module_name / "__init__.py"


def _load_shared(slug):
    """Load a dependency from the same file connectors loads it from,
    reusing an already-loaded copy of that same file so state is shared."""
    module_name = slug.replace("-", "_")
    path = _dep_path(slug)
    existing = sys.modules.get(module_name)
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file and Path(existing_file).resolve() == path.resolve():
            return existing
    return load_module(str(path), module_name)


def _make_target():
    kwargs = dict(
        profile_name="p",
        target_name="dev",
        type="duckdb",
        schema="main",
        database=None,
        threads=4,
        credentials={"path": ":memory:"},
    )
    try:
        project_config = _load_shared("project-config")
        return project_config.TargetConfig(**kwargs)
    except Exception:
        return SimpleNamespace(**kwargs)


def _records(buf):
    out = []
    for line in buf.getvalue().splitlines():
        line = line.strip()
        if line:
            out.append(json.loads(line))
    return out


def test_ac_conn_006_sql_events_logged_at_debug_only():
    pytest.importorskip("duckdb")
    dmt_logging = _load_shared("dmt-logging")
    repo_root = str(_gen_dir().parent)

    # Part 1: json at debug level
    dmt_logging.reset()
    buf = io.StringIO()
    conn = None
    try:
        dmt_logging.configure(fmt="json", level="debug", stream=buf)
        conn = connectors.connect(_make_target(), repo_root=repo_root)
        rows = conn.query("SELECT 42")
        assert len(rows) == 1
        with pytest.raises(connectors.QueryError):
            conn.execute("BROKEN")
    finally:
        if conn is not None:
            try:
                conn.close()
            except Exception:
                pass
        dmt_logging.reset()

    records = _records(buf)
    runs = [
        r for r in records
        if r.get("event") == "sql.run"
        and r.get("adapter") == "duckdb"
        and r.get("sql") == "SELECT 42"
    ]
    assert runs, records
    run = runs[0]
    assert run["level"] == "debug"
    assert isinstance(run["duration_ms"], int)
    assert not isinstance(run["duration_ms"], bool)
    assert run["duration_ms"] >= 0

    errors = [
        r for r in records
        if r.get("event") == "sql.error" and r.get("sql") == "BROKEN"
    ]
    assert errors, records
    assert all(r["level"] == "debug" for r in errors)

    # Part 2: level info -> nothing logged, error still raised
    dmt_logging.reset()
    buf2 = io.StringIO()
    conn2 = None
    try:
        conn2 = connectors.connect(_make_target(), repo_root=repo_root)
        dmt_logging.configure(fmt="json", level="info", stream=buf2)
        with pytest.raises(connectors.QueryError) as excinfo:
            conn2.execute("BROKEN")
        assert field(excinfo.value, "sql") == "BROKEN"
    finally:
        if conn2 is not None:
            try:
                conn2.close()
            except Exception:
                pass
        dmt_logging.reset()

    assert buf2.getvalue() == ""