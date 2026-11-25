# hotdocs-criterion: sha256:18c26ca8426cc9899ab0341356a3a7feaf26486fd0d9ed77810c3a61c194c80a
import importlib.util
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


def _load_dependency(slug):
    module_name = slug.replace("-", "_")
    gen = next(p for p in Path(deploy_executor.__file__).resolve().parents if p.name == "gen")
    base = gen / slug
    path = base / (module_name + ".py")
    if not path.is_file():
        path = base / module_name / "__init__.py"
    existing = sys.modules.get(module_name)
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file and Path(existing_file).resolve() == path.resolve():
            return existing
    return load_module(str(path), module_name)


class _Conn:
    """A connection with the documented connectors `Connection` API."""

    def __init__(self, raw, adapter_type, kind):
        self.raw = raw
        self.adapter_type = adapter_type
        self._kind = kind

    def _run(self, sql, params=None):
        if self._kind == "sqlite":
            stripped = sql.strip().upper()
            if stripped.startswith("CREATE SCHEMA"):
                return None
            cur = self.raw.cursor()
            cur.execute(sql, list(params or []))
            return cur
        self.raw.execute(sql, list(params or []))
        return self.raw

    def execute(self, sql, params=None):
        self._run(sql, params)
        return None

    def query(self, sql, params=None):
        cur = self._run(sql, params)
        if cur is None or cur.description is None:
            return []
        names = [d[0].lower() for d in cur.description]
        return [dict(zip(names, row)) for row in cur.fetchall()]

    def begin(self):
        if self._kind == "duckdb":
            self.raw.begin()
        else:
            self.raw.execute("BEGIN")

    def commit(self):
        self.raw.commit()

    def rollback(self):
        self.raw.rollback()

    def close(self):
        self.raw.close()

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()
        return False


def _make_connection():
    try:
        import duckdb  # noqa: F401
    except ImportError:
        duckdb = None
    if duckdb is not None:
        raw = duckdb.connect(database=":memory:", read_only=False)
        raw.execute("CREATE SCHEMA IF NOT EXISTS audit")
        raw.execute(
            "CREATE TABLE audit.dmt_deploy_lock ("
            "lock_name VARCHAR(512) NOT NULL, "
            "invocation_id VARCHAR(36) NOT NULL, "
            "holder VARCHAR(256), "
            "acquired_at TIMESTAMP WITH TIME ZONE NOT NULL)"
        )
        ts = "2026-11-24 10:00:00+00"
        conn = _Conn(raw, "duckdb", "duckdb")
    else:
        import sqlite3

        raw = sqlite3.connect(":memory:", isolation_level=None)
        raw.execute("ATTACH DATABASE ':memory:' AS audit")
        raw.execute(
            "CREATE TABLE audit.dmt_deploy_lock ("
            "lock_name VARCHAR(512) NOT NULL, "
            "invocation_id VARCHAR(36) NOT NULL, "
            "holder VARCHAR(256), "
            "acquired_at TIMESTAMP NOT NULL)"
        )
        ts = "2026-11-24T10:00:00Z"
        conn = _Conn(raw, "duckdb", "sqlite")
    rows = [
        ("shop/dev", "11111111-1111-1111-1111-111111111111", "alice@host1", ts),
        ("shop/dev", "22222222-2222-2222-2222-222222222222", "bob@host2", ts),
        ("shop/prod", "33333333-3333-3333-3333-333333333333", "carol@host3", ts),
    ]
    for r in rows:
        conn.execute(
            "INSERT INTO audit.dmt_deploy_lock (lock_name, invocation_id, holder, acquired_at) "
            "VALUES (?, ?, ?, ?)",
            list(r),
        )
    return conn


def test_release_lock_deletes_all_rows_for_project_target_and_returns_count():
    dialect_core = _load_dependency("dialect-core")
    dialect = dialect_core.BaseDialect()
    conn = _make_connection()
    try:
        result = deploy_executor.release_lock(conn, dialect, "audit", "shop", "dev")
        assert result == 2

        remaining = conn.query(
            "SELECT lock_name, invocation_id FROM audit.dmt_deploy_lock"
        )
        assert len(remaining) == 1
        assert field(remaining[0], "lock_name") == "shop/prod"
        assert field(remaining[0], "invocation_id") == "33333333-3333-3333-3333-333333333333"
    finally:
        try:
            conn.close()
        except Exception:
            pass