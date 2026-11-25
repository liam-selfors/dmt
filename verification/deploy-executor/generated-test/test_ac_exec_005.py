# hotdocs-criterion: sha256:025ee446879f06806d3b5338a9b0cf047fffff1dc3839486178a08b08f5692bb
import importlib.util
import json
import os
import sys
from pathlib import Path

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
    path = path.resolve()
    existing = sys.modules.get(module_name)
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file and Path(existing_file).resolve() == path:
            return existing
    return load_module(str(path), module_name)


def _column(name, type_, nullable):
    return {
        "name": name, "type": type_, "nullable": nullable, "default": None,
        "identity": False, "description": "", "classification": None, "tags": [],
        "accepted_values": None, "meta": {}, "renamed_from": None,
    }


def _manifest_dict(mt):
    node = {
        "unique_id": "entity.shop.t", "resource_type": "entity", "package": "shop",
        "name": "t", "database": None, "schema": "core", "source_name": None,
        "description": "", "subject_area": None, "tags": [], "owner": None, "meta": {},
        "columns": [_column("id", "bigint", False), _column("label", "string(20)", True)],
        "primary_key": {"name": "pk_t", "columns": ["id"], "enforcement": "auto"},
        "unique_keys": [], "foreign_keys": [], "checks": [], "indexes": [],
        "physical": {}, "grants": [], "renamed_from": None,
        "original_file_path": "models/t.yml",
    }
    return {
        "metadata": mt.new_metadata(),
        "project_name": "shop", "target_name": "dev", "adapter_type": "duckdb",
        "defaults": {"enforcement": "auto", "strict_constraints": False},
        "nodes": {"entity.shop.t": node},
    }


def _catalog_dict(mt):
    return {
        "metadata": mt.new_metadata(),
        "project_name": None, "target_name": "dev", "adapter_type": "duckdb",
        "defaults": {"enforcement": "auto", "strict_constraints": False},
        "nodes": {},
    }


def test_ac_exec_005_success_audit_row_and_lock_released():
    mt = _load_dep("manifest-types")
    dialect_core = _load_dep("dialect-core")
    planner = _load_dep("migration-planner")
    connectors = _load_dep("connectors")
    project_config = _load_dep("project-config")

    manifest = mt.manifest_from_dict(_manifest_dict(mt))
    catalog = mt.manifest_from_dict(_catalog_dict(mt))

    dialect = dialect_core.BaseDialect()
    plan = planner.plan(manifest, catalog, dialect)
    plan_steps = list(field(plan, "steps"))
    assert any(field(s, "kind") == "create_table" for s in plan_steps)

    target = project_config.TargetConfig(
        profile_name="shop", target_name="dev", type="duckdb", schema="main",
        database=None, threads=1, credentials={"path": ":memory:"},
    )
    conn = connectors.connect(target)
    try:
        result = deploy_executor.apply(
            plan, conn, dialect, manifest=manifest, audit_schema="dmt_meta",
        )
        assert field(result, "status") == "success"

        rows = conn.query(
            "SELECT status, steps_total, steps_succeeded, manifest_json, finished_at, "
            "dmt_version, project_name, target_name FROM dmt_meta.dmt_audit"
        )
        assert len(rows) == 1
        row = rows[0]
        assert row["status"] == "success"
        assert row["steps_total"] == len(plan_steps)
        assert row["steps_succeeded"] == len(plan_steps)
        assert row["finished_at"] is not None
        assert row["manifest_json"] is not None
        restored = mt.manifest_from_dict(json.loads(row["manifest_json"]))
        assert restored == manifest

        lock_rows = conn.query("SELECT lock_name FROM dmt_meta.dmt_deploy_lock")
        assert lock_rows == []

        created = conn.query(
            "SELECT table_name FROM information_schema.tables "
            "WHERE lower(table_schema) = 'core' AND lower(table_name) = 't'"
        )
        assert len(created) == 1
    finally:
        conn.close()