# hotdocs-criterion: sha256:64c1056c3ae389b15547965a4e779a54a970be16df98d401e8438f97fbe3dc18
import importlib.util
import json
import sqlite3
import sys
from pathlib import Path

import pytest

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


def _load_dep(slug):
    module_name = slug.replace("-", "_")
    base = _gen_dir() / slug
    flat = base / (module_name + ".py")
    path = flat if flat.is_file() else base / module_name / "__init__.py"
    existing = sys.modules.get(module_name)
    if existing is not None and getattr(existing, "__file__", None):
        try:
            if Path(existing.__file__).resolve() == path.resolve():
                return existing
        except OSError:
            pass
    return load_module(str(path), module_name)


def _query_error_class():
    try:
        connectors = _load_dep("connectors")
        return connectors.QueryError
    except Exception:
        return None


def _make_query_error(cls, sql, msg):
    if cls is None:
        return RuntimeError(msg)
    err = None
    for args, kwargs in (((), {"sql": sql, "message": msg}), ((sql, msg), {}), ((msg,), {})):
        try:
            err = cls(*args, **kwargs)
            break
        except TypeError:
            continue
    if err is None:
        err = cls.__new__(cls)
        Exception.__init__(err, msg)
    try:
        err.sql = sql
        err.message = msg
    except Exception:
        pass
    return err


class SqliteConnection:
    """A connection with the documented connectors Connection interface, backed by sqlite3."""

    adapter_type = "duckdb"

    def __init__(self, query_error_cls):
        self.raw = sqlite3.connect(":memory:", isolation_level=None)
        self._qe = query_error_cls

    def _run(self, sql, params):
        try:
            cur = self.raw.execute(sql, list(params or []))
        except sqlite3.Error as exc:
            raise _make_query_error(self._qe, sql, str(exc))
        return cur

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
        self.raw.close()

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()
        return False


def _node(uid, name):
    return {
        "unique_id": uid, "resource_type": "entity", "package": "shop",
        "name": name, "database": None, "schema": "core", "source_name": None,
        "description": "", "subject_area": None, "tags": [], "owner": None, "meta": {},
        "columns": [], "primary_key": None, "unique_keys": [], "foreign_keys": [],
        "checks": [], "indexes": [], "physical": {}, "grants": [], "renamed_from": None,
        "original_file_path": "models/" + name + ".yml",
    }


def _manifest(inv, target, node_name):
    uid = "entity.shop." + node_name
    return {
        "metadata": {"dmt_schema_version": 1, "dmt_version": "0.1.0",
                     "generated_at": "2026-11-16T10:00:00Z", "invocation_id": inv},
        "project_name": "shop", "target_name": target, "adapter_type": "duckdb",
        "defaults": {"enforcement": "auto", "strict_constraints": False},
        "nodes": {uid: _node(uid, node_name)},
    }


def test_read_previous_returns_latest_successful_manifest_and_none_without_audit_tables():
    dialect_core = _load_dep("dialect-core")
    dialect = dialect_core.BaseDialect()
    conn = SqliteConnection(_query_error_class())

    conn.raw.execute("ATTACH DATABASE ':memory:' AS dmt_meta")
    conn.raw.execute("ATTACH DATABASE ':memory:' AS empty_meta")
    conn.raw.execute(
        "CREATE TABLE dmt_meta.dmt_audit ("
        "invocation_id VARCHAR(36) NOT NULL PRIMARY KEY, project_name VARCHAR(256), "
        "target_name VARCHAR(256), status VARCHAR(16), started_at TEXT, finished_at TEXT, "
        "dmt_version VARCHAR(32), steps_total INTEGER, steps_succeeded INTEGER, "
        "manifest_json TEXT)"
    )
    conn.raw.execute(
        "CREATE TABLE dmt_meta.dmt_deploy_lock (lock_name VARCHAR(512) NOT NULL, "
        "invocation_id VARCHAR(36) NOT NULL, holder VARCHAR(256), acquired_at TEXT NOT NULL)"
    )

    m1 = _manifest("inv-m1", "dev", "m1_table")
    m2 = _manifest("inv-m2", "dev", "m2_table")
    m3 = _manifest("inv-m3", "dev", "m3_table")
    m4 = _manifest("inv-m4", "prod", "m4_table")

    rows = [
        # inserted out of chronological order on purpose
        ("inv-4", "shop", "prod", "success", "2026-11-16T12:30:00Z", "2026-11-16T13:00:00Z", m4),
        ("inv-3", "shop", "dev", "error", "2026-11-16T11:30:00Z", "2026-11-16T12:00:00Z", m3),
        ("inv-2", "shop", "dev", "success", "2026-11-16T10:30:00Z", "2026-11-16T11:00:00Z", m2),
        ("inv-1", "shop", "dev", "success", "2026-11-16T09:30:00Z", "2026-11-16T10:00:00Z", m1),
    ]
    for inv, proj, tgt, status, started, finished, man in rows:
        conn.raw.execute(
            "INSERT INTO dmt_meta.dmt_audit VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            [inv, proj, tgt, status, started, finished, "0.1.0", 1, 1, json.dumps(man)],
        )

    result = deploy_executor.read_previous(conn, dialect, "dmt_meta", "shop", "dev")
    assert result is not None
    nodes = field(result, "nodes")
    assert set(nodes.keys()) == {"entity.shop.m2_table"}
    assert field(result, "project_name") == "shop"
    assert field(result, "target_name") == "dev"
    metadata = field(result, "metadata")
    assert metadata["invocation_id"] == "inv-m2"

    missing = deploy_executor.read_previous(conn, dialect, "empty_meta", "shop", "dev")
    assert missing is None