# hotdocs-criterion: sha256:e19770121e399028a67608ed2fe269a25d25c0f88d2ed81a65f7a92eec3f8e73
import importlib.util
import os
import sys
from pathlib import Path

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


def load_dep(slug):
    module_name = slug.replace("-", "_")
    base = _gen_dir() / slug
    flat = base / (module_name + ".py")
    path = flat if flat.is_file() else base / module_name / "__init__.py"
    existing = sys.modules.get(module_name)
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file and os.path.realpath(existing_file) == os.path.realpath(str(path)):
            return existing
    return load_module(str(path), module_name)


class RecordingConnection:
    def __init__(self, inner):
        self._inner = inner
        self.recorded = []
        self.adapter_type = getattr(inner, "adapter_type", "duckdb")

    def execute(self, sql, params=None):
        self.recorded.append(sql)
        if params is None:
            return self._inner.execute(sql)
        return self._inner.execute(sql, params)

    def query(self, sql, params=None):
        if params is None:
            return self._inner.query(sql)
        return self._inner.query(sql, params)

    def begin(self):
        return self._inner.begin()

    def commit(self):
        return self._inner.commit()

    def rollback(self):
        return self._inner.rollback()

    def close(self):
        return self._inner.close()

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()
        return False

    def __getattr__(self, name):
        return getattr(self._inner, name)


def _empty_plan(migration_planner, manifest_types, tmp_path, name):
    import json

    d = {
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
    path = tmp_path / name
    path.write_text(json.dumps(d))
    return migration_planner.read_plan(str(path))


def _manifest(manifest_types):
    return manifest_types.manifest_from_dict({
        "metadata": manifest_types.new_metadata(),
        "project_name": "shop",
        "target_name": "dev",
        "adapter_type": "duckdb",
        "defaults": {"enforcement": "auto", "strict_constraints": False},
        "nodes": {},
    })


def test_ac_exec_012_schema_created_only_when_stored_name_missing(tmp_path):
    connectors = load_dep("connectors")
    dialect_core = load_dep("dialect-core")
    manifest_types = load_dep("manifest-types")
    migration_planner = load_dep("migration-planner")
    project_config = load_dep("project-config")

    target = project_config.TargetConfig(
        profile_name="shop",
        target_name="dev",
        type="duckdb",
        schema="main",
        database=None,
        threads=1,
        credentials={"path": ":memory:"},
    )
    inner = connectors.connect(target)
    inner.execute('CREATE SCHEMA "My Audit"')
    conn = RecordingConnection(inner)

    schemas_sql = (
        "SELECT 'main' AS schema_name UNION ALL SELECT 'Audit' AS schema_name "
        "UNION ALL SELECT 'My Audit' AS schema_name"
    )

    class TestDialect(dialect_core.BaseDialect):
        def introspection_queries(self, schemas, database=None):
            queries = dict(super().introspection_queries(schemas, database))
            queries["schemas"] = schemas_sql
            return queries

        def fold_identifier(self, name):
            return name.lower()

    dialect = TestDialect()
    manifest = _manifest(manifest_types)

    try:
        # First run: audit_schema "Audit" -> stored name "audit", not listed.
        conn.recorded.clear()
        plan1 = _empty_plan(migration_planner, manifest_types, tmp_path, "plan1.json")
        result1 = deploy_executor.apply(plan1, conn, dialect, manifest=manifest, audit_schema="Audit")
        recorded1 = list(conn.recorded)

        create_audit = dialect.create_schema("Audit")
        assert create_audit, "dialect.create_schema returned no statements"
        for stmt in create_audit:
            assert stmt in recorded1, (stmt, recorded1)
        assert field(result1, "status") == "success"
        rows = inner.query(
            "SELECT table_name FROM information_schema.tables "
            "WHERE lower(table_schema) = 'audit' AND table_name = 'dmt_audit'"
        )
        assert len(rows) == 1, rows

        # Second run: audit_schema "My Audit" -> stored as written, listed.
        conn.recorded.clear()
        plan2 = _empty_plan(migration_planner, manifest_types, tmp_path, "plan2.json")
        result2 = deploy_executor.apply(plan2, conn, dialect, manifest=manifest, audit_schema="My Audit")
        recorded2 = list(conn.recorded)

        create_my_audit = dialect.create_schema("My Audit")
        for stmt in create_my_audit:
            assert stmt not in recorded2, (stmt, recorded2)
        assert field(result2, "status") == "success"
        rows = inner.query(
            "SELECT table_name FROM information_schema.tables "
            "WHERE table_schema = 'My Audit' AND table_name = 'dmt_audit'"
        )
        assert len(rows) == 1, rows
    finally:
        try:
            inner.close()
        except Exception:
            pass