# hotdocs-criterion: sha256:384768e8927750a3e91e40b73dfc178806aded99beff2f898fad7a8d2045feef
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
    if existing is not None and getattr(existing, "__file__", None):
        try:
            if Path(existing.__file__).resolve() == path.resolve():
                return existing
        except OSError:
            pass
    return load_module(str(path), module_name)


def _manifest_dict():
    return {
        "metadata": {
            "dmt_schema_version": 1,
            "dmt_version": "0.1.0",
            "generated_at": "2026-11-16T10:00:00Z",
            "invocation_id": "test-invocation",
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
        },
    }


def _catalog_dict():
    return {
        "metadata": {
            "dmt_schema_version": 1,
            "dmt_version": "0.1.0",
            "generated_at": "2026-11-16T10:00:00Z",
            "invocation_id": "test-catalog",
        },
        "project_name": None,
        "target_name": "dev",
        "adapter_type": "duckdb",
        "defaults": {"enforcement": "auto", "strict_constraints": False},
        "nodes": {},
    }


def test_ac_plan_007_plan_to_dict_shape():
    manifest_types = _load_dep("manifest-types")
    dialect_core = _load_dep("dialect-core")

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

    # enforcement holds that entity's resolved modes
    node = manifest.nodes["entity.shop.customer"] if isinstance(
        manifest.nodes, dict
    ) else field(manifest, "nodes")["entity.shop.customer"]
    resolved = dialect_core.resolve_enforcement(node, dialect.capabilities)
    expected_modes = dict(field(resolved, "modes"))
    assert "pk_customer" in expected_modes

    enforcement = field(d, "enforcement")
    assert "entity.shop.customer" in enforcement
    assert dict(enforcement["entity.shop.customer"]) == expected_modes

    # steps numbered from 1
    steps = field(d, "steps")
    assert len(steps) >= 1
    assert field(steps[0], "index") == 1