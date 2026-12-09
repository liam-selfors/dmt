# hotdocs-criterion: sha256:496385e6374147624b17f9000a55ecafa6ab6c0bcade571455943d347f06977e
import importlib.util
import json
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
    return next(
        p for p in Path(deploy_executor.__file__).resolve().parents if p.name == "gen"
    )


def _dep(slug):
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


def _node_dict():
    return {
        "unique_id": "entity.shop.t",
        "resource_type": "entity",
        "package": "shop",
        "name": "t",
        "database": None,
        "schema": "core",
        "source_name": None,
        "description": "",
        "subject_area": None,
        "tags": [],
        "owner": None,
        "meta": {},
        "columns": [
            {
                "name": "id",
                "type": "integer",
                "nullable": False,
                "default": None,
                "identity": False,
                "description": "",
                "classification": None,
                "tags": [],
                "accepted_values": None,
                "meta": {},
                "renamed_from": None,
            },
            {
                "name": "label",
                "type": "string(50)",
                "nullable": True,
                "default": None,
                "identity": False,
                "description": "",
                "classification": None,
                "tags": [],
                "accepted_values": None,
                "meta": {},
                "renamed_from": None,
            },
        ],
        "primary_key": {"name": "pk_t", "columns": ["id"], "enforcement": "auto"},
        "unique_keys": [],
        "foreign_keys": [],
        "checks": [],
        "indexes": [],
        "physical": {},
        "grants": [],
        "renamed_from": None,
        "original_file_path": "models/t.yml",
    }


def _target(tmp_path):
    credentials = {"path": str(tmp_path / "dev.duckdb")}
    try:
        project_config = _dep("project-config")
        TargetConfig = getattr(project_config, "TargetConfig")
        return TargetConfig(
            profile_name="shop",
            target_name="dev",
            type="duckdb",
            schema="main",
            database=None,
            threads=1,
            credentials=credentials,
        )
    except Exception:
        return types.SimpleNamespace(
            profile_name="shop",
            target_name="dev",
            type="duckdb",
            schema="main",
            database=None,
            threads=1,
            credentials=credentials,
        )


def test_ac_exec_005_success_audit_row_and_lock_released(tmp_path):
    manifest_types = _dep("manifest-types")
    migration_planner = _dep("migration-planner")
    dialect_core = _dep("dialect-core")
    connectors = _dep("connectors")

    manifest_dict = {
        "metadata": manifest_types.new_metadata(),
        "project_name": "shop",
        "target_name": "dev",
        "adapter_type": "duckdb",
        "defaults": {"enforcement": "auto", "strict_constraints": False},
        "nodes": {"entity.shop.t": _node_dict()},
    }
    manifest = manifest_types.manifest_from_dict(manifest_dict)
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
    plan = migration_planner.plan(manifest, catalog, dialect, previous=None)
    steps = field(plan, "steps")
    assert len(steps) >= 1
    assert any("core.t" in field(s, "sql") for s in steps)

    audit_schema = "dmt_meta"
    conn = connectors.connect(_target(tmp_path))
    try:
        result = deploy_executor.apply(
            plan,
            conn,
            dialect,
            manifest=manifest,
            audit_schema=audit_schema,
        )
        assert field(result, "status") == "success"

        rows = conn.query(
            "SELECT status, steps_total, manifest_json FROM "
            + audit_schema
            + ".dmt_audit"
        )
        assert len(rows) == 1
        row = rows[0]
        assert row["status"] == "success"
        assert int(row["steps_total"]) == len(steps)
        assert row["manifest_json"] is not None
        restored = manifest_types.manifest_from_dict(json.loads(row["manifest_json"]))
        assert restored == manifest

        lock_rows = conn.query(
            "SELECT COUNT(*) AS n FROM " + audit_schema + ".dmt_deploy_lock"
        )
        assert int(lock_rows[0]["n"]) == 0
    finally:
        conn.close()