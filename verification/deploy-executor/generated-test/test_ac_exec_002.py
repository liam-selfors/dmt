# hotdocs-criterion: sha256:9ca73e0b54b85d61103b3911a897e09850cf0a84b10807fe9d68c24dbeee6365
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


def load_dependency(slug):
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


def _table_exists(conn, schema, table):
    rows = conn.query(
        "SELECT table_name FROM information_schema.tables "
        "WHERE lower(table_schema) = ? AND lower(table_name) = ?",
        [schema.lower(), table.lower()],
    )
    return len(rows) == 1


def test_ac_exec_002_audit_tables_created_once_and_runs_recorded(tmp_path):
    repo_root = str(tmp_path)

    manifest_types = load_dependency("manifest-types")
    dialect_core = load_dependency("dialect-core")
    connectors = load_dependency("connectors")
    project_config = load_dependency("project-config")
    migration_planner = load_dependency("migration-planner")

    target = project_config.TargetConfig(
        profile_name="shop",
        target_name="dev",
        type="duckdb",
        schema="main",
        database=None,
        threads=1,
        credentials={"path": ":memory:"},
    )
    conn = connectors.connect(target, repo_root=repo_root)
    try:
        dialect = dialect_core.BaseDialect()

        manifest = manifest_types.manifest_from_dict({
            "metadata": manifest_types.new_metadata(),
            "project_name": "shop",
            "target_name": "dev",
            "adapter_type": "duckdb",
            "defaults": {"enforcement": "auto", "strict_constraints": False},
            "nodes": {},
        })
        catalog = manifest_types.manifest_from_dict({
            "metadata": manifest_types.new_metadata(),
            "project_name": None,
            "target_name": "dev",
            "adapter_type": "duckdb",
            "defaults": {"enforcement": "auto", "strict_constraints": False},
            "nodes": {},
        })
        empty_plan = migration_planner.plan(manifest, catalog, dialect, repo_root=repo_root)
        assert list(field(empty_plan, "steps")) == []

        audit_schema = "dmt_meta"

        first = deploy_executor.apply(
            empty_plan, conn, dialect,
            manifest=manifest, audit_schema=audit_schema, repo_root=repo_root,
        )
        assert field(first, "status") == "success"

        assert _table_exists(conn, audit_schema, "dmt_audit")
        assert _table_exists(conn, audit_schema, "dmt_deploy_lock")

        # Second run must not try to create the tables again (that would error).
        second = deploy_executor.apply(
            empty_plan, conn, dialect,
            manifest=manifest, audit_schema=audit_schema, repo_root=repo_root,
        )
        assert field(second, "status") == "success"

        id1 = field(first, "invocation_id")
        id2 = field(second, "invocation_id")
        assert id1 and id2
        assert id1 != id2

        audit_rows = conn.query("SELECT invocation_id FROM dmt_meta.dmt_audit")
        ids = [r["invocation_id"] for r in audit_rows]
        assert sorted(ids) == sorted([id1, id2])
        assert ids.count(id1) == 1
        assert ids.count(id2) == 1

        lock_rows = conn.query("SELECT lock_name FROM dmt_meta.dmt_deploy_lock")
        assert lock_rows == []
    finally:
        conn.close()