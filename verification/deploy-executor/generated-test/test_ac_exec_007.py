# hotdocs-criterion: sha256:ea07ad50cebf2c79358693a61a7748fcd613ad5d2c76175e85045440a587cf23
"""AC-EXEC-007: release_lock deletes every lock row for the project/target
and returns how many existed (R-EXEC-007)."""

import importlib.util
import sqlite3
import sys
from pathlib import Path

import pytest

import deploy_executor


AUDIT_SCHEMA = "dmt_meta"


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def _load_dialect_core():
    gen = next(
        p for p in Path(deploy_executor.__file__).resolve().parents if p.name == "gen"
    )
    base = gen / "dialect-core"
    flat = base / "dialect_core.py"
    path = flat if flat.is_file() else base / "dialect_core" / "__init__.py"
    existing = sys.modules.get("dialect_core")
    if existing is not None and getattr(existing, "__file__", None):
        if Path(existing.__file__).resolve() == path.resolve():
            return existing
    return load_module(str(path), "dialect_core")


class _DuckConnection:
    """Connection per comp-connectors' documented interface, over raw duckdb."""

    adapter_type = "duckdb"

    def __init__(self, raw):
        self.raw = raw

    def execute(self, sql, params=None):
        if params is None:
            self.raw.execute(sql)
        else:
            self.raw.execute(sql, list(params))

    def query(self, sql, params=None):
        self.execute(sql, params)
        desc = self.raw.description or []
        names = [d[0].lower() for d in desc]
        return [dict(zip(names, row)) for row in self.raw.fetchall()]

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

    def __exit__(self, *exc):
        self.close()
        return False


class _SqliteConnection:
    """Same interface over stdlib sqlite3 (fallback when duckdb is absent)."""

    adapter_type = "duckdb"

    def __init__(self, raw):
        self.raw = raw

    def execute(self, sql, params=None):
        cur = self.raw.cursor()
        cur.execute(sql, list(params) if params is not None else [])
        cur.close()

    def query(self, sql, params=None):
        cur = self.raw.cursor()
        cur.execute(sql, list(params) if params is not None else [])
        names = [d[0].lower() for d in (cur.description or [])]
        rows = [dict(zip(names, row)) for row in cur.fetchall()]
        cur.close()
        return rows

    def begin(self):
        self.raw.execute("BEGIN")

    def commit(self):
        self.raw.execute("COMMIT")

    def rollback(self):
        self.raw.execute("ROLLBACK")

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
        raw.execute("CREATE SCHEMA " + AUDIT_SCHEMA)
        raw.execute(
            "CREATE TABLE " + AUDIT_SCHEMA + ".dmt_deploy_lock ("
            "lock_name VARCHAR(512) NOT NULL, "
            "invocation_id VARCHAR(36) NOT NULL, "
            "holder VARCHAR(256), "
            "acquired_at TIMESTAMP WITH TIME ZONE NOT NULL)"
        )
        return _DuckConnection(raw)
    raw = sqlite3.connect(":memory:", isolation_level=None)
    raw.execute("ATTACH DATABASE ':memory:' AS " + AUDIT_SCHEMA)
    raw.execute(
        "CREATE TABLE " + AUDIT_SCHEMA + ".dmt_deploy_lock ("
        "lock_name VARCHAR(512) NOT NULL, "
        "invocation_id VARCHAR(36) NOT NULL, "
        "holder VARCHAR(256), "
        "acquired_at TIMESTAMP WITH TIME ZONE NOT NULL)"
    )
    return _SqliteConnection(raw)


def test_release_lock_deletes_only_matching_rows_and_returns_count():
    dialect_core = _load_dialect_core()
    dialect = dialect_core.BaseDialect(quoting=False)

    conn = _make_connection()
    try:
        insert = (
            "INSERT INTO " + AUDIT_SCHEMA + ".dmt_deploy_lock "
            "(lock_name, invocation_id, holder, acquired_at) "
            "VALUES (?, ?, ?, CURRENT_TIMESTAMP)"
        )
        conn.execute(insert, ["shop/dev", "11111111-1111-1111-1111-111111111111", "alice@host1"])
        conn.execute(insert, ["shop/dev", "22222222-2222-2222-2222-222222222222", "bob@host2"])
        conn.execute(insert, ["shop/prod", "33333333-3333-3333-3333-333333333333", "carol@host3"])

        released = deploy_executor.release_lock(conn, dialect, AUDIT_SCHEMA, "shop", "dev")

        assert released == 2

        remaining = conn.query(
            "SELECT lock_name, invocation_id FROM " + AUDIT_SCHEMA + ".dmt_deploy_lock"
        )
        assert len(remaining) == 1
        assert remaining[0]["lock_name"] == "shop/prod"
        assert remaining[0]["invocation_id"] == "33333333-3333-3333-3333-333333333333"
    finally:
        try:
            conn.close()
        except Exception:
            pass