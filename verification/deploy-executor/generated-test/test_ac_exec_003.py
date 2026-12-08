# hotdocs-criterion: sha256:1d7eb6fc6268910b8a9e321322d1f3d6943afb68bbd4752afd75c3eaef025342
"""AC-EXEC-003: a lock held by another invocation blocks apply; break_lock clears it.

Given a DuckDB connection where a lock row for "shop/dev" from another
invocation, holder "ops@host", acquired one hour ago, exists
When apply is called; then with break_lock True
Then the first raises LockHeld with holder "ops@host" and leaves exactly the
other row; the second succeeds and afterwards no lock row remains.
"""

import importlib.util
import json
import os
import sys
import uuid
from pathlib import Path

import pytest

import deploy_executor

duckdb = pytest.importorskip("duckdb")


AUDIT_SCHEMA = "dmt_meta"
OTHER_INVOCATION = str(uuid.uuid4())
OTHER_HOLDER = "ops@host"
LOCK_NAME = "shop/dev"


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def _gen_dir():
    return next(
        p for p in Path(deploy_executor.__file__).resolve().parents if p.name == "gen"
    )


def _dependency(slug):
    """Load a dependency the same way the real loader does (tool root copy),
    reusing an already-loaded module of the same file so classes are shared."""
    module_name = slug.replace("-", "_")
    base = _gen_dir() / slug
    flat = base / (module_name + ".py")
    path = flat if flat.is_file() else base / module_name / "__init__.py"
    path = path.resolve()
    existing = sys.modules.get(module_name)
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file and os.path.realpath(existing_file) == os.path.realpath(str(path)):
            return existing
    return load_module(str(path), module_name)


class DuckConnection:
    """Stand-in for connectors.Connection over a raw DuckDB connection,
    with the documented method signatures and return shapes."""

    adapter_type = "duckdb"

    def __init__(self):
        self.raw = duckdb.connect(database=":memory:", read_only=False)

    def execute(self, sql, params=None):
        if params is None:
            self.raw.execute(sql)
        else:
            self.raw.execute(sql, list(params))
        return None

    def query(self, sql, params=None):
        if params is None:
            self.raw.execute(sql)
        else:
            self.raw.execute(sql, list(params))
        if self.raw.description is None:
            return []
        cols = [d[0].lower() for d in self.raw.description]
        return [dict(zip(cols, row)) for row in self.raw.fetchall()]

    def begin(self):
        self.raw.begin()

    def commit(self):
        self.raw.commit()

    def rollback(self):
        self.raw.rollback()

    def close(self):
        self.raw.close()

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, tb):
        self.close()
        return False


def _metadata():
    return {
        "dmt_schema_version": 1,
        "dmt_version": "0.1.0",
        "generated_at": "2026-11-16T10:00:00Z",
        "invocation_id": str(uuid.uuid4()),
    }


def _manifest():
    manifest_types = _dependency("manifest-types")
    return manifest_types.manifest_from_dict(
        {
            "metadata": _metadata(),
            "project_name": "shop",
            "target_name": "dev",
            "adapter_type": "duckdb",
            "defaults": {"enforcement": "auto", "strict_constraints": False},
            "nodes": {},
        }
    )


def _plan(tmp_path):
    migration_planner = _dependency("migration-planner")
    plan_path = tmp_path / "plan.json"
    plan_path.write_text(
        json.dumps(
            {
                "metadata": _metadata(),
                "project_name": "shop",
                "target_name": "dev",
                "adapter_type": "duckdb",
                "steps": [],
                "summary": {"additive": 0, "safe": 0, "destructive": 0},
                "has_destructive": False,
                "enforcement": {},
                "warnings": [],
                "unmanaged": [],
            }
        ),
        encoding="utf-8",
    )
    return migration_planner.read_plan(str(plan_path))


def _dialect():
    dialect_core = _dependency("dialect-core")
    return dialect_core.BaseDialect()


def _seed(conn):
    conn.execute("CREATE SCHEMA IF NOT EXISTS " + AUDIT_SCHEMA)
    conn.execute(
        "CREATE TABLE " + AUDIT_SCHEMA + ".dmt_audit ("
        "invocation_id VARCHAR(36) NOT NULL, "
        "project_name VARCHAR(256), "
        "target_name VARCHAR(256), "
        "status VARCHAR(16), "
        "started_at TIMESTAMP WITH TIME ZONE, "
        "finished_at TIMESTAMP WITH TIME ZONE, "
        "dmt_version VARCHAR(32), "
        "steps_total INTEGER, "
        "steps_succeeded INTEGER, "
        "manifest_json VARCHAR, "
        "CONSTRAINT pk_dmt_audit PRIMARY KEY (invocation_id))"
    )
    conn.execute(
        "CREATE TABLE " + AUDIT_SCHEMA + ".dmt_deploy_lock ("
        "lock_name VARCHAR(512) NOT NULL, "
        "invocation_id VARCHAR(36) NOT NULL, "
        "holder VARCHAR(256), "
        "acquired_at TIMESTAMP WITH TIME ZONE NOT NULL)"
    )
    conn.execute(
        "INSERT INTO " + AUDIT_SCHEMA + ".dmt_deploy_lock "
        "(lock_name, invocation_id, holder, acquired_at) "
        "VALUES (?, ?, ?, CURRENT_TIMESTAMP - INTERVAL '1 hour')",
        [LOCK_NAME, OTHER_INVOCATION, OTHER_HOLDER],
    )


def _lock_rows(conn):
    return conn.query(
        "SELECT lock_name, invocation_id, holder, acquired_at FROM "
        + AUDIT_SCHEMA
        + ".dmt_deploy_lock"
    )


def test_ac_exec_003_lock_held_then_break_lock(tmp_path):
    conn = DuckConnection()
    try:
        _seed(conn)
        dialect = _dialect()
        manifest = _manifest()

        # First apply: the other invocation's lock blocks it.
        with pytest.raises(deploy_executor.LockHeld) as excinfo:
            deploy_executor.apply(
                _plan(tmp_path),
                conn,
                dialect,
                manifest=manifest,
                audit_schema=AUDIT_SCHEMA,
            )
        assert field(excinfo.value, "holder") == OTHER_HOLDER
        assert field(excinfo.value, "acquired_at") is not None

        rows = _lock_rows(conn)
        assert len(rows) == 1, rows
        assert rows[0]["lock_name"] == LOCK_NAME
        assert rows[0]["invocation_id"] == OTHER_INVOCATION
        assert rows[0]["holder"] == OTHER_HOLDER

        # Second apply with break_lock: succeeds and leaves no lock row.
        result = deploy_executor.apply(
            _plan(tmp_path),
            conn,
            dialect,
            manifest=manifest,
            audit_schema=AUDIT_SCHEMA,
            break_lock=True,
        )
        assert field(result, "status") == "success"

        rows = _lock_rows(conn)
        assert rows == [], rows
    finally:
        conn.close()