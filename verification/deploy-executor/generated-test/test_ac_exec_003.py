# hotdocs-criterion: sha256:64cd99c256ab478a8b4d324292c77020ef795bc2daee61a60f2e1d6083533182
import importlib.util
import os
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


def load_dependency(slug):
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


class DuckConnection:
    """A Connection matching connectors' documented interface, over raw duckdb."""

    adapter_type = "duckdb"

    def __init__(self):
        import duckdb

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
        desc = self.raw.description or []
        names = [d[0].lower() for d in desc]
        rows = self.raw.fetchall()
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


AUDIT_SCHEMA = "dmt_meta"
OTHER_INVOCATION = "11111111-2222-3333-4444-555555555555"


def _lock_rows(conn):
    return conn.query(
        "SELECT lock_name, invocation_id, holder FROM "
        + AUDIT_SCHEMA
        + ".dmt_deploy_lock ORDER BY invocation_id"
    )


def test_ac_exec_003_lock_held_then_break_lock():
    manifest_types = load_dependency("manifest-types")
    dialect_core = load_dependency("dialect-core")
    migration_planner = load_dependency("migration-planner")

    manifest = manifest_types.manifest_from_dict(
        {
            "metadata": manifest_types.new_metadata(),
            "project_name": "shop",
            "target_name": "dev",
            "adapter_type": "duckdb",
            "defaults": {"enforcement": "auto", "strict_constraints": False},
            "nodes": {},
        }
    )
    catalog = manifest_types.manifest_from_dict(
        {
            "metadata": manifest_types.new_metadata(),
            "project_name": None,
            "target_name": "dev",
            "adapter_type": "duckdb",
            "defaults": {"enforcement": "auto", "strict_constraints": False},
            "nodes": {},
        }
    )
    dialect = dialect_core.BaseDialect()
    the_plan = migration_planner.plan(manifest, catalog, dialect)

    conn = DuckConnection()
    try:
        conn.execute("CREATE SCHEMA " + AUDIT_SCHEMA)
        conn.execute(
            "CREATE TABLE " + AUDIT_SCHEMA + ".dmt_audit (\n"
            "  invocation_id VARCHAR(36) NOT NULL,\n"
            "  project_name VARCHAR(256),\n"
            "  target_name VARCHAR(256),\n"
            "  status VARCHAR(16),\n"
            "  started_at TIMESTAMP WITH TIME ZONE,\n"
            "  finished_at TIMESTAMP WITH TIME ZONE,\n"
            "  dmt_version VARCHAR(32),\n"
            "  steps_total INTEGER,\n"
            "  steps_succeeded INTEGER,\n"
            "  manifest_json VARCHAR,\n"
            "  CONSTRAINT pk_dmt_audit PRIMARY KEY (invocation_id)\n"
            ")"
        )
        conn.execute(
            "CREATE TABLE " + AUDIT_SCHEMA + ".dmt_deploy_lock (\n"
            "  lock_name VARCHAR(512) NOT NULL,\n"
            "  invocation_id VARCHAR(36) NOT NULL,\n"
            "  holder VARCHAR(256),\n"
            "  acquired_at TIMESTAMP WITH TIME ZONE NOT NULL\n"
            ")"
        )
        conn.execute(
            "INSERT INTO " + AUDIT_SCHEMA + ".dmt_deploy_lock "
            "(lock_name, invocation_id, holder, acquired_at) "
            "VALUES (?, ?, ?, now() - INTERVAL 1 HOUR)",
            ["shop/dev", OTHER_INVOCATION, "ops@host"],
        )

        # First apply: lock is held by another invocation.
        with pytest.raises(deploy_executor.LockHeld) as excinfo:
            deploy_executor.apply(
                the_plan,
                conn,
                dialect,
                manifest=manifest,
                audit_schema=AUDIT_SCHEMA,
            )
        assert field(excinfo.value, "holder") == "ops@host"

        rows = _lock_rows(conn)
        assert len(rows) == 1
        assert rows[0]["lock_name"] == "shop/dev"
        assert rows[0]["invocation_id"] == OTHER_INVOCATION
        assert rows[0]["holder"] == "ops@host"

        # Second apply: break the lock.
        result = deploy_executor.apply(
            the_plan,
            conn,
            dialect,
            manifest=manifest,
            audit_schema=AUDIT_SCHEMA,
            break_lock=True,
        )
        assert field(result, "status") == "success"

        remaining = _lock_rows(conn)
        assert remaining == []
    finally:
        try:
            conn.close()
        except Exception:
            pass