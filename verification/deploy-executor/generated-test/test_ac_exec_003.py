# hotdocs-criterion: sha256:d2110670d56609ab5d4f685d363f8c3b4c42ee4fd9d36040c8fcfc5e4867ab95
import importlib.util
import inspect
import json
import os
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

import deploy_executor

duckdb = pytest.importorskip("duckdb")


AUDIT_SCHEMA = "dmt_meta"
LOCK_NAME = "shop/dev"
OTHER_INVOCATION = "11111111-2222-3333-4444-555555555555"
OTHER_HOLDER = "ops@host"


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


class DuckConnection:
    """A connection with the documented connectors Connection interface."""

    adapter_type = "duckdb"

    def __init__(self):
        self.raw = duckdb.connect(database=":memory:", read_only=False)

    def execute(self, sql, params=None):
        if params is None:
            self.raw.execute(sql)
        else:
            self.raw.execute(sql, params)

    def query(self, sql, params=None):
        if params is None:
            self.raw.execute(sql)
        else:
            self.raw.execute(sql, params)
        description = self.raw.description or []
        names = [d[0].lower() for d in description]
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


def _make_dialect():
    dialect_core = _dependency("dialect-core")
    base_cls = dialect_core.BaseDialect
    candidate = None
    try:
        duck = _dependency("dialect-duckdb")
        for _name, obj in vars(duck).items():
            if (
                inspect.isclass(obj)
                and issubclass(obj, base_cls)
                and obj is not base_cls
                and getattr(obj, "__module__", None) == duck.__name__
            ):
                candidate = obj
                break
    except Exception:
        candidate = None
    cls = candidate or base_cls
    try:
        return cls(quoting=False)
    except TypeError:
        return cls()


def _make_manifest():
    manifest_types = _dependency("manifest-types")
    return manifest_types.manifest_from_dict(
        {
            "metadata": manifest_types.new_metadata(),
            "project_name": "shop",
            "target_name": "dev",
            "adapter_type": "duckdb",
            "defaults": {"enforcement": "auto", "strict_constraints": False},
            "nodes": {},
        }
    )


def _make_plan(tmp_path):
    manifest_types = _dependency("manifest-types")
    migration_planner = _dependency("migration-planner")
    plan_dict = {
        "metadata": manifest_types.new_metadata(),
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
    path = os.path.join(str(tmp_path), "plan.json")
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(plan_dict, fh)
    return migration_planner.read_plan(path)


def _lock_rows(conn):
    return conn.query(
        "SELECT lock_name, invocation_id, holder FROM "
        + AUDIT_SCHEMA
        + ".dmt_deploy_lock ORDER BY invocation_id"
    )


def test_ac_exec_003_lock_held_then_break_lock(tmp_path):
    conn = DuckConnection()
    try:
        conn.execute("CREATE SCHEMA IF NOT EXISTS " + AUDIT_SCHEMA)
        conn.execute(
            "CREATE TABLE "
            + AUDIT_SCHEMA
            + ".dmt_deploy_lock (lock_name VARCHAR(512) NOT NULL, "
            + "invocation_id VARCHAR(36) NOT NULL, holder VARCHAR(256), "
            + "acquired_at TIMESTAMP WITH TIME ZONE NOT NULL)"
        )
        hour_ago = (datetime.now(timezone.utc) - timedelta(hours=1)).replace(microsecond=0)
        acquired_text = hour_ago.strftime("%Y-%m-%d %H:%M:%S") + "+00"
        conn.execute(
            "INSERT INTO "
            + AUDIT_SCHEMA
            + ".dmt_deploy_lock (lock_name, invocation_id, holder, acquired_at) VALUES ("
            + "?, ?, ?, CAST(" + repr(acquired_text) + " AS TIMESTAMP WITH TIME ZONE))",
            [LOCK_NAME, OTHER_INVOCATION, OTHER_HOLDER],
        )

        dialect = _make_dialect()
        manifest = _make_manifest()

        # First call: the lock is held by the other invocation.
        with pytest.raises(deploy_executor.LockHeld) as excinfo:
            deploy_executor.apply(
                _make_plan(tmp_path),
                conn,
                dialect,
                manifest=manifest,
                audit_schema=AUDIT_SCHEMA,
            )
        assert field(excinfo.value, "holder") == OTHER_HOLDER
        assert field(excinfo.value, "acquired_at") is not None

        rows = _lock_rows(conn)
        assert len(rows) == 1
        assert rows[0]["lock_name"] == LOCK_NAME
        assert rows[0]["invocation_id"] == OTHER_INVOCATION
        assert rows[0]["holder"] == OTHER_HOLDER

        # Second call: break_lock clears the other row and the apply succeeds.
        result = deploy_executor.apply(
            _make_plan(tmp_path),
            conn,
            dialect,
            manifest=manifest,
            audit_schema=AUDIT_SCHEMA,
            break_lock=True,
        )
        assert field(result, "status") == "success"

        assert _lock_rows(conn) == []
    finally:
        try:
            conn.close()
        except Exception:
            pass