# hotdocs-criterion: sha256:5980ad96e6c6e8f486ee6ccf1ad22e37178d5a8fb8fa948072f6a63bda09799f
import importlib.util
import json
import os
import sys
import types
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
        if existing_file and Path(existing_file).resolve() == path.resolve():
            return existing
    return load_module(str(path), module_name)


class RecordingConnection:
    def __init__(self, inner):
        self._inner = inner
        self.recorded = []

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

    @property
    def adapter_type(self):
        return self._inner.adapter_type

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()
        return False

    def __getattr__(self, name):
        return getattr(self._inner, name)


def _target_config():
    values = dict(
        profile_name="shop",
        target_name="dev",
        type="duckdb",
        schema="main",
        database=None,
        threads=1,
        credentials={"path": ":memory:"},
    )
    try:
        project_config = load_dep("project-config")
        return project_config.TargetConfig(**values)
    except Exception:
        return types.SimpleNamespace(**values)


def _connect():
    connectors = load_dep("connectors")
    return connectors.connect(_target_config())


def _manifest():
    manifest_types = load_dep("manifest-types")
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


def _empty_plan(tmp_path):
    manifest_types = load_dep("manifest-types")
    migration_planner = load_dep("migration-planner")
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
    path = tmp_path / "plan.json"
    path.write_text(json.dumps(d), encoding="utf-8")
    return migration_planner.read_plan(str(path))


def _table_exists(conn, schema, table):
    rows = conn.query(
        "SELECT table_name FROM information_schema.tables "
        "WHERE table_schema = " + "'" + schema + "'"
        + " AND table_name = " + "'" + table + "'"
    )
    return len(rows) > 0


def test_ac_exec_011_schemas_query_uses_stored_name(tmp_path):
    dialect_core = load_dep("dialect-core")

    class SchemasDialect(dialect_core.BaseDialect):
        def introspection_queries(self, schemas, database=None):
            queries = dict(super().introspection_queries(schemas, database))
            queries["schemas"] = (
                "SELECT 'main' AS schema_name UNION ALL "
                "SELECT 'dmt_meta' AS schema_name"
            )
            return queries

        def fold_identifier(self, name):
            return name.lower()

    inner = _connect()
    try:
        inner.execute("CREATE SCHEMA dmt_meta")
        conn = RecordingConnection(inner)
        dialect = SchemasDialect()

        result1 = deploy_executor.apply(
            _empty_plan(tmp_path), conn, dialect,
            manifest=_manifest(), audit_schema="dmt_meta",
        )
        result2 = deploy_executor.apply(
            _empty_plan(tmp_path), conn, dialect,
            manifest=_manifest(), audit_schema="DMT_META",
        )

        forbidden = set(dialect.create_schema("dmt_meta")) | set(dialect.create_schema("DMT_META"))
        recorded = [s.strip() for s in conn.recorded]
        for stmt in forbidden:
            assert stmt.strip() not in recorded, (stmt, conn.recorded)

        assert field(result1, "status") == "success"
        assert field(result2, "status") == "success"
        assert _table_exists(inner, "dmt_meta", "dmt_audit")
    finally:
        try:
            inner.close()
        except Exception:
            pass


def test_ac_exec_011_plain_base_dialect_creates_schema(tmp_path):
    dialect_core = load_dep("dialect-core")

    inner = _connect()
    try:
        inner.execute("CREATE SCHEMA dmt_meta")
        conn = RecordingConnection(inner)
        dialect = dialect_core.BaseDialect()

        deploy_executor.apply(
            _empty_plan(tmp_path), conn, dialect,
            manifest=_manifest(), audit_schema="dmt_meta2",
        )

        expected = dialect.create_schema("dmt_meta2")
        recorded = [s.strip() for s in conn.recorded]
        assert expected
        for stmt in expected:
            assert stmt.strip() in recorded, (stmt, conn.recorded)
        assert _table_exists(inner, "dmt_meta2", "dmt_audit")
    finally:
        try:
            inner.close()
        except Exception:
            pass