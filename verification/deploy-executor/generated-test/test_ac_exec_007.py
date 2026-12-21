# hotdocs-criterion: sha256:706526fe097446aa114c9ea7a082eab1e735ae948e0b73b0140ebe3f518e2d38
import importlib.util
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
    return next(
        p for p in Path(deploy_executor.__file__).resolve().parents if p.name == "gen"
    )


def _load_dialect_core():
    existing = sys.modules.get("dialect_core")
    base = _gen_dir() / "dialect-core"
    flat = base / "dialect_core.py"
    path = flat if flat.is_file() else base / "dialect_core" / "__init__.py"
    if existing is not None and getattr(existing, "__file__", None):
        if Path(existing.__file__).resolve() == path.resolve():
            return existing
    return load_module(str(path), "dialect_core")


class DuckConnection:
    """A stand-in matching connectors' documented Connection interface."""

    adapter_type = "duckdb"

    def __init__(self, raw):
        self.raw = raw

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
        desc = self.raw.description or []
        names = [d[0].lower() for d in desc]
        rows = self.raw.fetchall() if desc else []
        return [dict(zip(names, row)) for row in rows]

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


def test_release_lock_deletes_all_rows_for_project_and_target():
    duckdb = pytest.importorskip("duckdb")
    dialect_core = _load_dialect_core()
    dialect = dialect_core.BaseDialect()

    raw = duckdb.connect(database=":memory:", read_only=False)
    conn = DuckConnection(raw)
    audit_schema = "dmt_meta"

    raw.execute("CREATE SCHEMA " + audit_schema)
    raw.execute(
        "CREATE TABLE " + audit_schema + ".dmt_deploy_lock ("
        "lock_name VARCHAR(512) NOT NULL, "
        "invocation_id VARCHAR(36) NOT NULL, "
        "holder VARCHAR(256), "
        "acquired_at TIMESTAMP WITH TIME ZONE NOT NULL)"
    )
    insert = (
        "INSERT INTO " + audit_schema + ".dmt_deploy_lock "
        "(lock_name, invocation_id, holder, acquired_at) VALUES (?, ?, ?, ?)"
    )
    raw.execute(
        insert,
        ["shop/dev", "11111111-1111-1111-1111-111111111111", "a@h1",
         "2026-11-16 10:00:00+00"],
    )
    raw.execute(
        insert,
        ["shop/dev", "22222222-2222-2222-2222-222222222222", "b@h2",
         "2026-11-16 10:05:00+00"],
    )
    raw.execute(
        insert,
        ["shop/prod", "33333333-3333-3333-3333-333333333333", "c@h3",
         "2026-11-16 10:10:00+00"],
    )

    try:
        result = deploy_executor.release_lock(conn, dialect, audit_schema, "shop", "dev")

        assert result == 2
        assert not isinstance(result, bool)

        raw.execute(
            "SELECT lock_name, invocation_id FROM " + audit_schema + ".dmt_deploy_lock"
        )
        remaining = raw.fetchall()
        assert len(remaining) == 1
        assert remaining[0][0] == "shop/prod"
        assert remaining[0][1] == "33333333-3333-3333-3333-333333333333"
    finally:
        try:
            raw.close()
        except Exception:
            pass