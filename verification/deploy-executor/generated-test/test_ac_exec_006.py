# hotdocs-criterion: sha256:2b755f2ad672a9a607d26ca3a16cc801d69cb38d999cf46b3235c841a70301b8
import importlib.util
import json
import sys
from pathlib import Path

import pytest

import deploy_executor


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def _gen_dir():
    return next(p for p in Path(deploy_executor.__file__).resolve().parents if p.name == "gen")


def _load_dep(slug):
    module_name = slug.replace("-", "_")
    base = _gen_dir() / slug
    flat = base / (module_name + ".py")
    path = flat if flat.is_file() else base / module_name / "__init__.py"
    if not path.is_file():
        return None
    existing = sys.modules.get(module_name)
    if existing is not None:
        f = getattr(existing, "__file__", None)
        if f and Path(f).resolve() == path.resolve():
            return existing
    return load_module(str(path), module_name)


def _query_error_class():
    try:
        connectors = _load_dep("connectors")
    except Exception:
        connectors = None
    if connectors is not None and hasattr(connectors, "QueryError"):
        return connectors.QueryError
    return RuntimeError


def _make_error(cls, sql, message):
    try:
        err = cls(sql, message)
    except TypeError:
        err = cls(message)
    try:
        err.sql = sql
        err.message = message
    except Exception:
        pass
    return err


class FakeConnection:
    """Implements the documented connectors Connection API over a real engine."""

    def __init__(self, raw, kind):
        self._raw = raw
        self._kind = kind
        self.adapter_type = "duckdb" if kind == "duckdb" else "sqlite"
        self._qe = _query_error_class()

    def _run(self, sql, params):
        try:
            if self._kind == "duckdb":
                if params:
                    self._raw.execute(sql, list(params))
                else:
                    self._raw.execute(sql)
                desc = self._raw.description
                rows = self._raw.fetchall() if desc else []
            else:
                cur = self._raw.cursor()
                if params:
                    cur.execute(sql, list(params))
                else:
                    cur.execute(sql)
                desc = cur.description
                rows = cur.fetchall() if desc else []
        except Exception as exc:
            raise _make_error(self._qe, sql, str(exc))
        if not desc:
            return []
        names = [d[0].lower() for d in desc]
        return [dict(zip(names, r)) for r in rows]

    def execute(self, sql, params=None):
        self._run(sql, params)
        return None

    def query(self, sql, params=None):
        return self._run(sql, params)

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

    def __exit__(self, *a):
        self.close()
        return False


def _node(uid, name):
    return {
        "unique_id": uid, "resource_type": "entity", "package": "shop",
        "name": name, "database": None, "schema": "core", "source_name": None,
        "description": "", "subject_area": None, "tags": [], "owner": None,
        "meta": {}, "columns": [
            {"name": "id", "type": "bigint", "nullable": False, "default": None,
             "identity": False, "description": "", "classification": None,
             "tags": [], "accepted_values": None, "meta": {}, "renamed_from": None}
        ],
        "primary_key": None, "unique_keys": [], "foreign_keys": [], "checks": [],
        "indexes": [], "physical": {}, "grants": [], "renamed_from": None,
        "original_file_path": "models/" + name + ".yml",
    }


def _manifest(inv, target, names):
    return {
        "metadata": {"dmt_schema_version": 1, "dmt_version": "0.1.0",
                     "generated_at": "2026-11-16T10:00:00Z", "invocation_id": inv},
        "project_name": "shop", "target_name": target, "adapter_type": "duckdb",
        "defaults": {"enforcement": "auto", "strict_constraints": False},
        "nodes": {"entity.shop." + n: _node("entity.shop." + n, n) for n in names},
    }


def _open_engine():
    try:
        import duckdb  # noqa: F401
    except Exception:
        duckdb = None
    if duckdb is not None:
        raw = duckdb.connect(database=":memory:", read_only=False)
        raw.execute("CREATE SCHEMA audit")
        raw.execute("CREATE SCHEMA empty_audit")
        ts = "TIMESTAMPTZ"
        return raw, "duckdb", ts
    import sqlite3
    raw = sqlite3.connect(":memory:")
    raw.execute("ATTACH DATABASE ':memory:' AS audit")
    raw.execute("ATTACH DATABASE ':memory:' AS empty_audit")
    raw.execute("CREATE TABLE empty_audit.placeholder (x INTEGER)")
    return raw, "sqlite", "TEXT"


def test_read_previous_returns_latest_success_for_project_target_and_none_without_tables():
    dialect_core = _load_dep("dialect-core")
    assert dialect_core is not None
    dialect = dialect_core.BaseDialect()

    raw, kind, ts = _open_engine()
    conn = FakeConnection(raw, kind)

    conn.execute(
        "CREATE TABLE audit.dmt_audit ("
        "invocation_id VARCHAR(36) NOT NULL, project_name VARCHAR(256), "
        "target_name VARCHAR(256), status VARCHAR(16), started_at " + ts + ", "
        "finished_at " + ts + ", dmt_version VARCHAR(32), steps_total INTEGER, "
        "steps_succeeded INTEGER, manifest_json VARCHAR, "
        "CONSTRAINT pk_dmt_audit PRIMARY KEY (invocation_id))"
    )
    conn.execute(
        "CREATE TABLE audit.dmt_deploy_lock (lock_name VARCHAR(512) NOT NULL, "
        "invocation_id VARCHAR(36) NOT NULL, holder VARCHAR(256), "
        "acquired_at " + ts + " NOT NULL)"
    )

    m1 = _manifest("inv-m1", "dev", ["customer"])
    m2 = _manifest("inv-m2", "dev", ["customer", "orders"])
    m3 = _manifest("inv-m3", "dev", ["customer", "orders", "payments"])
    m4 = _manifest("inv-m4", "prod", ["refunds"])

    rows = [
        # M2 inserted first physically, but it finished later than M1.
        ("inv-m2", "shop", "dev", "success",
         "2026-11-02 10:00:00+00:00", "2026-11-02 10:05:00+00:00", m2),
        ("inv-m1", "shop", "dev", "success",
         "2026-11-01 10:00:00+00:00", "2026-11-01 10:05:00+00:00", m1),
        ("inv-m3", "shop", "dev", "error",
         "2026-11-03 10:00:00+00:00", "2026-11-03 10:05:00+00:00", m3),
        ("inv-m4", "shop", "prod", "success",
         "2026-11-04 10:00:00+00:00", "2026-11-04 10:05:00+00:00", m4),
    ]
    for inv, proj, tgt, status, started, finished, man in rows:
        conn.execute(
            "INSERT INTO audit.dmt_audit (invocation_id, project_name, target_name, "
            "status, started_at, finished_at, dmt_version, steps_total, "
            "steps_succeeded, manifest_json) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            [inv, proj, tgt, status, started, finished, "0.1.0", 1,
             1 if status == "success" else 0, json.dumps(man)],
        )

    result = deploy_executor.read_previous(conn, dialect, "audit", "shop", "dev")
    assert result is not None
    assert field(result, "project_name") == "shop"
    assert field(result, "target_name") == "dev"
    assert field(field(result, "metadata"), "invocation_id") == "inv-m2"
    assert sorted(field(result, "nodes").keys()) == sorted(m2["nodes"].keys())

    missing = deploy_executor.read_previous(conn, dialect, "empty_audit", "shop", "dev")
    assert missing is None