# hotdocs-criterion: sha256:bfd015ba19540494c2fd40116285054b2a561a370ceb928b94e7b3c28116aeec
import importlib.util
import sys
from pathlib import Path

import selector_engine


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def _load_manifest_types():
    gen = next(
        p for p in Path(selector_engine.__file__).resolve().parents if p.name == "gen"
    )
    base = gen / "manifest-types"
    flat = base / "manifest_types.py"
    path = flat if flat.is_file() else base / "manifest_types" / "__init__.py"
    return load_module(str(path), "manifest_types")


def _node(name, foreign_keys=None, tags=None):
    return {
        "unique_id": "entity.shop." + name,
        "resource_type": "entity",
        "package": "shop",
        "name": name,
        "database": None,
        "schema": "core",
        "source_name": None,
        "description": "",
        "subject_area": None,
        "tags": list(tags or []),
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
        "primary_key": None,
        "unique_keys": [],
        "foreign_keys": list(foreign_keys or []),
        "checks": [],
        "indexes": [],
        "physical": {},
        "grants": [],
        "renamed_from": None,
        "original_file_path": "models/" + name + ".yml",
    }


def _manifest_dict():
    fk = {
        "name": "fk_orders_customer",
        "columns": ["customer_id"],
        "ref_unique_id": "entity.shop.customer",
        "referenced_columns": ["customer_id"],
        "on_delete": "no_action",
        "on_update": "no_action",
        "cardinality": "many_to_one",
        "optional": False,
        "enforcement": "auto",
    }
    return {
        "metadata": {
            "dmt_schema_version": 1,
            "dmt_version": "0.1.0",
            "generated_at": "2026-11-16T10:00:00Z",
            "invocation_id": "00000000-0000-0000-0000-000000000000",
        },
        "project_name": "shop",
        "target_name": "dev",
        "adapter_type": "duckdb",
        "defaults": {"enforcement": "auto", "strict_constraints": False},
        "nodes": {
            "entity.shop.customer": _node("customer", tags=["core"]),
            "entity.shop.orders": _node("orders", foreign_keys=[fk], tags=["core"]),
        },
    }


def test_atom_matching_nothing_contributes_empty_set_and_does_not_raise():
    manifest_types = _load_manifest_types()
    manifest = manifest_types.manifest_from_dict(_manifest_dict())

    result = selector_engine.select(manifest, ["tag:nothing customer"])

    assert list(result) == ["entity.shop.customer"]


def test_atom_matching_nothing_alone_yields_empty_result():
    manifest_types = _load_manifest_types()
    manifest = manifest_types.manifest_from_dict(_manifest_dict())

    result = selector_engine.select(manifest, ["tag:nothing"])

    assert list(result) == []