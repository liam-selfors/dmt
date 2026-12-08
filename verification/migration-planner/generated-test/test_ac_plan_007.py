# hotdocs-criterion: sha256:b43e5451bc648796ff5476395cfd01168a59620cab014f2821570c48d005896d
"""AC-PLAN-007: plan_to_dict of a plan creating one table on duckdb.

Given a plan creating one table on duckdb
When plan_to_dict is called
Then it has keys metadata, project_name, target_name, adapter_type, steps,
summary, has_destructive, enforcement, warnings, unmanaged; enforcement holds
that entity's modes; steps[0].index is 1
"""

import importlib.util
import json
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


ENTITY_ID = "entity.shop.customer"


def _metadata():
    return {
        "dmt_schema_version": 1,
        "dmt_version": "0.1.0",
        "generated_at": "2026-11-16T10:00:00Z",
        "invocation_id": "00000000-0000-0000-0000-000000000000",
    }


def _customer_node():
    return {
        "unique_id": ENTITY_ID,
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
                "type": "string(100)",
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


def _build():
    manifest_types = _load_dependency("manifest-types")
    dialect_core = _load_dependency("dialect-core")

    manifest = manifest_types.manifest_from_dict(
        {
            "metadata": _metadata(),
            "project_name": "shop",
            "target_name": "dev",
            "adapter_type": "duckdb",
            "defaults": {"enforcement": "auto", "strict_constraints": False},
            "nodes": {ENTITY_ID: _customer_node()},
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
    return manifest, catalog, dialect, dialect_core


def test_plan_to_dict_keys_enforcement_and_step_numbering():
    manifest, catalog, dialect, dialect_core = _build()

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

    # The dict is the plan.json content: it must be JSON-serializable.
    json.dumps(d)

    # enforcement holds that entity's resolved modes.
    enforcement = field(d, "enforcement")
    assert ENTITY_ID in enforcement
    node = field(manifest, "nodes")[ENTITY_ID]
    resolved = dialect_core.resolve_enforcement(node, field(dialect, "capabilities"))
    expected_modes = dict(field(resolved, "modes"))
    assert "pk_customer" in expected_modes
    assert dict(enforcement[ENTITY_ID]) == expected_modes

    # Steps are numbered from 1.
    steps = field(d, "steps")
    assert len(steps) >= 1
    assert field(steps[0], "index") == 1

    # The plan creates exactly that table.
    create_steps = [s for s in steps if field(s, "kind") == "create_table"]
    assert create_steps
    assert all(field(s, "unique_id") == ENTITY_ID for s in create_steps)
    assert field(d, "has_destructive") is False