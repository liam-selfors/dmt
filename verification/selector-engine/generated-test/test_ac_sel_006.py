# hotdocs-criterion: sha256:088f26796e0c8892f89942c09ae0214d5a497bc6e7aac2248fe45e20fc6de590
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


def _column(name, type_="bigint", nullable=True):
    return {
        "name": name,
        "type": type_,
        "nullable": nullable,
        "default": None,
        "identity": False,
        "description": "",
        "classification": None,
        "tags": [],
        "accepted_values": None,
        "meta": {},
        "renamed_from": None,
    }


def _node(name, columns):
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
        "tags": [],
        "owner": None,
        "meta": {},
        "columns": columns,
        "primary_key": None,
        "unique_keys": [],
        "foreign_keys": [],
        "checks": [],
        "indexes": [],
        "physical": {},
        "grants": [],
        "renamed_from": None,
        "original_file_path": "models/" + name + ".yml",
    }


def _manifest_dict(nodes):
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
        "nodes": {n["unique_id"]: n for n in nodes},
    }


def _manifests():
    mt = _load_manifest_types()
    previous_nodes = [
        _node("customer", [_column("customer_id", nullable=False)]),
        _node("orders", [_column("order_id", nullable=False)]),
    ]
    current_nodes = [
        _node("customer", [_column("customer_id", nullable=False)]),
        _node(
            "orders",
            [_column("order_id", nullable=False), _column("amount", "decimal(18,2)")],
        ),
        _node("refund", [_column("refund_id", nullable=False)]),
    ]
    previous = mt.manifest_from_dict(_manifest_dict(previous_nodes))
    current = mt.manifest_from_dict(_manifest_dict(current_nodes))
    return current, previous


def test_state_modified_includes_new_and_modified():
    current, previous = _manifests()
    result = selector_engine.select(current, ["state:modified"], previous=previous)
    assert list(result) == ["entity.shop.orders", "entity.shop.refund"]


def test_state_new_only_new():
    current, previous = _manifests()
    result = selector_engine.select(current, ["state:new"], previous=previous)
    assert list(result) == ["entity.shop.refund"]