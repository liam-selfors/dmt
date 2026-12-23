# hotdocs-criterion: sha256:d28d5e0bdd4c5fb065aaee7c557cbbb231cd6672555ebc793c1fdd25f2c3f971
import importlib.util
import json
import sys
from pathlib import Path

import pytest

import migration_planner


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
        p for p in Path(migration_planner.__file__).resolve().parents if p.name == "gen"
    )


def _load_dependency(slug):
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


def _node(unique_id, name, schema):
    return {
        "unique_id": unique_id,
        "resource_type": "entity",
        "package": "shop",
        "name": name,
        "database": None,
        "schema": schema,
        "source_name": None,
        "description": "",
        "subject_area": None,
        "tags": [],
        "owner": None,
        "meta": {},
        "columns": [
            {
                "name": "customer_id",
                "type": "bigint",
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
                "name": "email",
                "type": "string(200)",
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
        "primary_key": {
            "name": "pk_customer",
            "columns": ["customer_id"],
            "enforcement": "auto",
        },
        "unique_keys": [],
        "foreign_keys": [],
        "checks": [],
        "indexes": [],
        "physical": {},
        "grants": [],
        "renamed_from": None,
        "original_file_path": "models/customer.yml",
    }


def _build_plan():
    manifest_types = _load_dependency("manifest-types")
    dialect_core = _load_dependency("dialect-core")

    manifest = manifest_types.manifest_from_dict(
        {
            "metadata": manifest_types.new_metadata(),
            "project_name": "shop",
            "target_name": "dev",
            "adapter_type": "duckdb",
            "defaults": {"enforcement": "auto", "strict_constraints": False},
            "nodes": {
                "entity.shop.customer": _node("entity.shop.customer", "customer", "core")
            },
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
    return migration_planner.plan(manifest, catalog, dialect)


def test_ac_plan_008_write_and_read_plan(tmp_path):
    p = _build_plan()
    assert len(field(p, "steps")) > 0

    target = tmp_path / "target"
    assert not target.exists()
    migration_planner.write_plan(p, str(target))

    plan_json = target / "plan.json"
    plan_sql = target / "plan.sql"
    assert plan_json.is_file()
    assert plan_sql.is_file()

    # First: read_plan rebuilds a plan equal to the original.
    back = migration_planner.read_plan(str(plan_json))
    assert back == p
    assert migration_planner.plan_to_dict(back) == migration_planner.plan_to_dict(p)

    # Second: a missing path raises PlanError.
    missing = tmp_path / "nowhere" / "plan.json"
    with pytest.raises(migration_planner.PlanError):
        migration_planner.read_plan(str(missing))

    # Third: a plan.json whose dmt_schema_version is 9 raises PlanError.
    data = json.loads(plan_json.read_text(encoding="utf-8"))
    data["metadata"]["dmt_schema_version"] = 9
    bad_dir = tmp_path / "bad"
    bad_dir.mkdir()
    bad_path = bad_dir / "plan.json"
    bad_path.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
    with pytest.raises(migration_planner.PlanError):
        migration_planner.read_plan(str(bad_path))