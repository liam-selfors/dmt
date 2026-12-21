# hotdocs-criterion: sha256:ab2702f6bb522c142392906529fed862fd83e2588e4e505aaf9a091745143bb5
import importlib.util
import os
import sys
from pathlib import Path

import migration_planner


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def _gen_dir():
    return next(p for p in Path(migration_planner.__file__).resolve().parents if p.name == "gen")


def _load_dependency(slug):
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


def _manifest_dict():
    return {
        "metadata": {
            "dmt_schema_version": 1,
            "dmt_version": "0.0.0",
            "generated_at": "2026-11-16T10:00:00Z",
            "invocation_id": "inv-1",
        },
        "project_name": "shop",
        "target_name": "dev",
        "adapter_type": "duckdb",
        "defaults": {"enforcement": "auto", "strict_constraints": False},
        "nodes": {
            "entity.shop.customer": {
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
                    }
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
        },
    }


def _catalog_dict():
    return {
        "metadata": {
            "dmt_schema_version": 1,
            "dmt_version": "0.0.0",
            "generated_at": "2026-11-16T10:00:00Z",
            "invocation_id": "inv-2",
        },
        "project_name": None,
        "target_name": "dev",
        "adapter_type": "duckdb",
        "defaults": {"enforcement": "auto", "strict_constraints": False},
        "nodes": {},
    }


def test_ac_plan_007_plan_to_dict_shape():
    manifest_types = _load_dependency("manifest-types")
    dialect_core = _load_dependency("dialect-core")

    manifest = manifest_types.manifest_from_dict(_manifest_dict())
    catalog = manifest_types.manifest_from_dict(_catalog_dict())
    dialect = dialect_core.BaseDialect()

    p = migration_planner.plan(manifest, catalog, dialect)
    d = migration_planner.plan_to_dict(p)

    assert isinstance(d, dict)
    expected_keys = {
        "metadata",
        "project_name",
        "target_name",
        "adapter_type",
        "steps",
        "summary",
        "has_destructive",
        "enforcement",
        "warnings",
        "unmanaged",
    }
    assert set(d.keys()) == expected_keys

    enforcement = d["enforcement"]
    assert "entity.shop.customer" in enforcement
    assert dict(enforcement["entity.shop.customer"]) == {"pk_customer": "native"}

    steps = d["steps"]
    assert len(steps) >= 1
    assert field(steps[0], "index") == 1