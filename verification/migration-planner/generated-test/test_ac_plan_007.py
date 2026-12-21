# hotdocs-criterion: sha256:030c9a26354b7fde54825e855f0216e3a6eb62d51f3dbfb0422f1a04d7a247d0
import importlib.util
import sys
from pathlib import Path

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


def _load_dep(slug):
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


def _customer_node():
    return {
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
                "name": "name",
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


def _metadata():
    return {
        "dmt_schema_version": 1,
        "dmt_version": "0.0.0",
        "generated_at": "2026-11-16T10:00:00Z",
        "invocation_id": "test-invocation",
    }


def test_ac_plan_007_plan_to_dict_shape():
    manifest_types = _load_dep("manifest-types")
    dialect_core = _load_dep("dialect-core")

    manifest = manifest_types.manifest_from_dict(
        {
            "metadata": _metadata(),
            "project_name": "shop",
            "target_name": "dev",
            "adapter_type": "duckdb",
            "defaults": {"enforcement": "auto", "strict_constraints": False},
            "nodes": {"entity.shop.customer": _customer_node()},
        }
    )
    catalog = manifest_types.manifest_from_dict(
        {
            "metadata": _metadata(),
            "project_name": None,
            "target_name": "dev",
            "adapter_type": "duckdb",
            "defaults": {"enforcement": "auto", "strict_constraints": False},
            "nodes": {},
        }
    )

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

    assert d["project_name"] == "shop"
    assert d["target_name"] == "dev"
    assert d["adapter_type"] == "duckdb"

    # enforcement holds the entity's resolved modes
    node = manifest.nodes["entity.shop.customer"]
    resolved = dialect_core.resolve_enforcement(node, dialect.capabilities)
    expected_modes = field(resolved, "modes")
    enforcement = d["enforcement"]
    assert "entity.shop.customer" in enforcement
    assert enforcement["entity.shop.customer"] == expected_modes
    assert "pk_customer" in enforcement["entity.shop.customer"]

    # steps are numbered from 1
    steps = d["steps"]
    assert len(steps) >= 1
    assert field(steps[0], "index") == 1