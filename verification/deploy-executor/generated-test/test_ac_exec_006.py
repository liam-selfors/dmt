# hotdocs-criterion: sha256:43eeb4745b6915ff723b6cb43471ee74e50c31c722d14c4777c64ba770f694a3
"""AC-EXEC-006: read_previous returns the manifest of the most recent
successful apply for the project and target, and None on a schema
without audit tables."""

import importlib.util
import json
import sqlite3
import sys
from pathlib import Path

import deploy_executor


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _gen_dir():
    return next(p for p in Path(deploy_executor.__file__).resolve().parents if p.name == "gen")


def _dependency(slug):
    module_name = slug.replace("-", "_")
    base = _gen_dir() / slug
    flat = base / (module_name + ".py")
    path = flat if flat.is_file() else base / module_name / "__init__.py"
    existing = sys.modules.get(module_name)
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file and Path(existing_file).resolve() == path.resolve():
            return existing
    return load_module(str(path), module_name)


def _query_error_class():
    try:
        connectors = _dependency("connectors")
        return getattr(connectors, "QueryError")
    except Exception:
        return RuntimeError


def _make_query_error(cls, sql, message):
    try:
        err = cls.__new__(cls)
        Exception.__init__(err, message)
    except Exception:
        err = RuntimeError(message)
    try:
        err.sql = sql
        err.message = message
    except Exception:
        pass
    return err


class FakeConnection:
    """A connectors-Connection-shaped object backed by sqlite3."""

    adapter_type = "duckdb"

    def __init__(self, raw, query_error_cls):
        self.raw = raw
        self.query_error_cls = query_error_cls
        self.sql_log = []

    def _run(self, sql, params):
        self.sql_log.append(sql)
        try:
            cur = self.raw.cursor()
            cur.execute(sql, list(params or []))
            return cur
        except sqlite3.Error as exc:
            raise _make_query_error(self.query_error_cls, sql, str(exc))

    def execute(self, sql, params=None):
        self._run(sql, params)
        return None

    def query(self, sql, params=None):
        cur = self._run(sql, params)
        if cur.description is None:
            return []
        names = [d[0].lower() for d in cur.description]
        return [dict(zip(names, row)) for row in cur.fetchall()]

    def begin(self):
        pass

    def commit(self):
        pass

    def rollback(self):
        pass

    def close(self):
        pass

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()
        return False


def _node(unique_id, name):
    return {
        "unique_id": unique_id, "resource_type": "entity", "package": "shop",
        "name": name, "database": None, "schema": "core", "source_name": None,
        "description": "", "subject_area": None, "tags": [], "owner": None,
        "meta": {},
        "columns": [{
            "name": name + "_id", "type": "bigint", "nullable": False,
            "default": None, "identity": False, "description": "",
            "classification": None, "tags": [], "accepted_values": None,
            "meta": {}, "renamed_from": None,
        }],
        "primary_key": None, "unique_keys": [], "foreign_keys": [],
        "checks": [], "indexes": [], "physical": {}, "grants": [],
        "renamed_from": None, "original_file_path": "models/" + name + ".yml",
    }


def _manifest(invocation_id, target_name, names):
    return {
        "metadata": {"dmt_schema_version": 1, "dmt_version": "0.1.0",
                     "generated_at": "2026-11-16T10:00:00Z",
                     "invocation_id": invocation_id},
        "project_name": "shop", "target_name": target_name,
        "adapter_type": "duckdb",
        "defaults": {"enforcement": "auto", "strict_constraints": False},
        "nodes": {"entity.shop." + n: _node("entity.shop." + n, n) for n in names},
    }


CREATE_AUDIT = (
    "CREATE TABLE audit.dmt_audit ("
    "invocation_id VARCHAR(36) NOT NULL PRIMARY KEY, "
    "project_name VARCHAR(256), target_name VARCHAR(256), status VARCHAR(16), "
    "started_at TEXT, finished_at TEXT, dmt_version VARCHAR(32), "
    "steps_total INTEGER, steps_succeeded INTEGER, manifest_json TEXT)"
)
CREATE_LOCK = (
    "CREATE TABLE audit.dmt_deploy_lock ("
    "lock_name VARCHAR(512) NOT NULL, invocation_id VARCHAR(36) NOT NULL, "
    "holder VARCHAR(256), acquired_at TEXT NOT NULL)"
)


def _build_db():
    raw = sqlite3.connect(":memory:")
    raw.execute("ATTACH DATABASE ':memory:' AS audit")
    raw.execute("ATTACH DATABASE ':memory:' AS empty_audit")
    raw.execute(CREATE_AUDIT)
    raw.execute(CREATE_LOCK)
    m1 = _manifest("inv-m1", "dev", ["customer"])
    m2 = _manifest("inv-m2", "dev", ["customer", "orders"])
    m3 = _manifest("inv-m3", "dev", ["customer", "orders", "payment"])
    m4 = _manifest("inv-m4", "prod", ["customer", "orders", "refund"])
    rows = [
        ("inv-m1", "shop", "dev", "success", "2026-11-16T10:00:00Z", "2026-11-16T10:01:00Z", m1),
        ("inv-m2", "shop", "dev", "success", "2026-11-16T11:00:00Z", "2026-11-16T11:01:00Z", m2),
        ("inv-m3", "shop", "dev", "error", "2026-11-16T12:00:00Z", "2026-11-16T12:01:00Z", m3),
        ("inv-m4", "shop", "prod", "success", "2026-11-16T13:00:00Z", "2026-11-16T13:01:00Z", m4),
    ]
    for inv, proj, tgt, status, started, finished, man in rows:
        raw.execute(
            "INSERT INTO audit.dmt_audit (invocation_id, project_name, target_name, status, "
            "started_at, finished_at, dmt_version, steps_total, steps_succeeded, manifest_json) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            [inv, proj, tgt, status, started, finished, "0.1.0", 1, 1, json.dumps(man)],
        )
    raw.commit()
    return raw


def _make_dialect(calls):
    dialect_core = _dependency("dialect-core")

    class RecordingDialect(dialect_core.BaseDialect):
        def limit_query(self, sql, n):
            calls.append(n)
            return super().limit_query(sql, n)

    return RecordingDialect(quoting=False)


def test_ac_exec_006_read_previous_latest_success_and_missing_tables():
    raw = _build_db()
    conn = FakeConnection(raw, _query_error_class())
    limit_calls = []
    dialect = _make_dialect(limit_calls)

    first = deploy_executor.read_previous(conn, dialect, "audit", "shop", "dev")
    assert first is not None
    assert field(first, "project_name") == "shop"
    assert field(first, "target_name") == "dev"
    assert field(field(first, "metadata"), "invocation_id") == "inv-m2"
    assert sorted(field(first, "nodes").keys()) == [
        "entity.shop.customer", "entity.shop.orders",
    ]
    assert 1 in limit_calls

    second = deploy_executor.read_previous(conn, dialect, "empty_audit", "shop", "dev")
    assert second is None

    raw.close()