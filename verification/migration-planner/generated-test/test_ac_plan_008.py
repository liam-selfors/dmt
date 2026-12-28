# hotdocs-criterion: sha256:8c80cd7081ceb6f5197a92b598d85c6d8efa5844c73992db8ad6dd61b428036b
"""AC-PLAN-008: write_plan / read_plan round trip, plan.sql written, and
read_plan raising PlanError for a missing file or a wrong dmt_schema_version."""

import dataclasses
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
    path = path.resolve()
    existing = sys.modules.get(module_name)
    if existing is not None and getattr(existing, "__file__", None):
        try:
            if Path(existing.__file__).resolve() == path:
                return existing
        except OSError:
            pass
    return load_module(str(path), module_name)


def _duckdb_dialect():
    dialect_core = _load_dependency("dialect-core")
    base = dialect_core.BaseDialect

    class DuckBase(base):
        name = "duckdb"
        variant = None
        capabilities = dataclasses.replace(base.capabilities, dialect="duckdb")

    return DuckBase()


def _manifest_and_catalog():
    manifest_types = _load_dependency("manifest-types")
    metadata = manifest_types.new_metadata()
    node = {
        "unique_id": "entity.shop.customer",
        "resource_type": "entity",
        "package": "shop",
        "name": "customer",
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
                "name": "label",
                "type": "string",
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
            "enforcement": "native",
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
    manifest = manifest_types.manifest_from_dict(
        {
            "metadata": dict(metadata),
            "project_name": "shop",
            "target_name": "dev",
            "adapter_type": "duckdb",
            "defaults": {"enforcement": "auto", "strict_constraints": False},
            "nodes": {"entity.shop.customer": node},
        }
    )
    catalog = manifest_types.manifest_from_dict(
        {
            "metadata": dict(metadata),
            "project_name": None,
            "target_name": "dev",
            "adapter_type": "duckdb",
            "defaults": {"enforcement": "auto", "strict_constraints": False},
            "nodes": {},
        }
    )
    return manifest, catalog


def test_ac_plan_008_write_and_read_plan(tmp_path):
    manifest, catalog = _manifest_and_catalog()
    dialect = _duckdb_dialect()
    original = migration_planner.plan(manifest, catalog, dialect)
    assert len(field(original, "steps")) > 0

    target = tmp_path / "target"
    migration_planner.write_plan(original, str(target))

    plan_json = target / "plan.json"
    plan_sql = target / "plan.sql"
    assert plan_json.is_file()
    assert plan_sql.is_file()

    # First: the round trip equals the original plan.
    rebuilt = migration_planner.read_plan(str(plan_json))
    assert rebuilt == original
    assert migration_planner.plan_to_dict(rebuilt) == migration_planner.plan_to_dict(original)

    # Second: a missing path raises PlanError.
    missing = tmp_path / "nowhere" / "plan.json"
    assert not missing.exists()
    with pytest.raises(migration_planner.PlanError):
        migration_planner.read_plan(str(missing))

    # Third: a plan.json whose dmt_schema_version is 9 raises PlanError.
    data = json.loads(plan_json.read_text())
    data["metadata"]["dmt_schema_version"] = 9
    wrong_dir = tmp_path / "wrong"
    wrong_dir.mkdir()
    wrong = wrong_dir / "plan.json"
    wrong.write_text(json.dumps(data, indent=2) + "\n")
    with pytest.raises(migration_planner.PlanError):
        migration_planner.read_plan(str(wrong))