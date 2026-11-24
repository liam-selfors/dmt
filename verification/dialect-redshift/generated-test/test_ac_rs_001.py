# hotdocs-criterion: sha256:a03e368bd7ef248c3fc33b0060dcd718faa1422447bd4b64200a92270f2b5426
import importlib.util
import os
import sys
from pathlib import Path

import dialect_redshift


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _gen_dir():
    return next(p for p in Path(dialect_redshift.__file__).resolve().parents if p.name == "gen")


def _dependency(slug):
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


def _node_dict():
    uid = "entity.shop.orders"
    return uid, {
        "unique_id": uid,
        "resource_type": "entity",
        "package": "shop",
        "name": "orders",
        "database": None,
        "schema": "core",
        "source_name": None,
        "description": "",
        "subject_area": None,
        "tags": [],
        "owner": None,
        "meta": {},
        "columns": [
            {"name": "order_id", "type": "bigint", "nullable": False, "default": None,
             "identity": False, "description": "", "classification": None, "tags": [],
             "accepted_values": None, "meta": {}, "renamed_from": None},
            {"name": "order_code", "type": "string(20)", "nullable": True, "default": None,
             "identity": False, "description": "", "classification": None, "tags": [],
             "accepted_values": None, "meta": {}, "renamed_from": None},
            {"name": "parent_id", "type": "bigint", "nullable": True, "default": None,
             "identity": False, "description": "", "classification": None, "tags": [],
             "accepted_values": None, "meta": {}, "renamed_from": None},
            {"name": "amount", "type": "decimal(10,2)", "nullable": True, "default": None,
             "identity": False, "description": "", "classification": None, "tags": [],
             "accepted_values": None, "meta": {}, "renamed_from": None},
        ],
        "primary_key": {"name": "pk_orders", "columns": ["order_id"], "enforcement": "auto"},
        "unique_keys": [
            {"name": "uq_orders_code", "columns": ["order_code"], "enforcement": "auto"},
        ],
        "foreign_keys": [
            {"name": "fk_orders_parent", "columns": ["parent_id"],
             "ref_unique_id": uid, "referenced_columns": ["order_id"],
             "on_delete": "no_action", "on_update": "no_action",
             "cardinality": "many_to_one", "optional": False, "enforcement": "auto"},
        ],
        "checks": [
            {"name": "ck_orders_amount", "expression": "amount >= 0", "enforcement": "auto"},
        ],
        "indexes": [],
        "physical": {},
        "grants": [],
        "renamed_from": None,
        "original_file_path": "models/orders.yml",
    }


def test_resolve_enforcement_all_auto_on_redshift():
    d = dialect_redshift.dialect()

    dialect_core = _dependency("dialect-core")
    manifest_types = _dependency("manifest-types")

    uid, node_d = _node_dict()
    manifest = manifest_types.manifest_from_dict({
        "metadata": {"dmt_schema_version": 1, "dmt_version": "0.1.0",
                     "generated_at": "2026-11-16T10:00:00Z", "invocation_id": "x"},
        "project_name": "shop",
        "target_name": "dev",
        "adapter_type": "redshift",
        "defaults": {"enforcement": "auto", "strict_constraints": False},
        "nodes": {uid: node_d},
    })
    nodes = field(manifest, "nodes")
    node = nodes[uid]

    capabilities = field(d, "capabilities")
    result = dialect_core.resolve_enforcement(node, capabilities)

    modes = field(result, "modes")
    assert modes["pk_orders"] == "informational"
    assert modes["uq_orders_code"] == "informational"
    assert modes["fk_orders_parent"] == "informational"
    assert modes["ck_orders_amount"] == "test"
    assert len(modes) == 4

    kinds = field(result, "kinds")
    assert kinds["pk_orders"] == "primary_key"
    assert kinds["uq_orders_code"] == "unique"
    assert kinds["fk_orders_parent"] == "foreign_key"
    assert kinds["ck_orders_amount"] == "check"

    assert list(field(result, "errors")) == []