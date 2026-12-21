# hotdocs-criterion: sha256:e62bfa1b626f1b335556cbfd49a11e1ff4e2228905a4c16fac93b542fa3c9928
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
    gen = next(p for p in Path(selector_engine.__file__).resolve().parents if p.name == "gen")
    base = gen / "manifest-types"
    flat = base / "manifest_types.py"
    path = flat if flat.is_file() else base / "manifest_types" / "__init__.py"
    existing = sys.modules.get("manifest_types")
    if existing is not None and getattr(existing, "__file__", None):
        try:
            if Path(existing.__file__).resolve() == path.resolve():
                return existing
        except OSError:
            pass
    return load_module(str(path), "manifest_types")


def _fk(name, ref):
    return {
        "name": name,
        "columns": ["ref_id"],
        "ref_unique_id": ref,
        "referenced_columns": ["id"],
        "on_delete": "no_action",
        "on_update": "no_action",
        "cardinality": "many_to_one",
        "optional": False,
        "enforcement": "auto",
    }


def _node(name, fks):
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
        "columns": [],
        "primary_key": None,
        "unique_keys": [],
        "foreign_keys": fks,
        "checks": [],
        "indexes": [],
        "physical": {},
        "grants": [],
        "renamed_from": None,
        "original_file_path": "models/" + name + ".yml",
    }


def _chain_manifest():
    mt = _load_manifest_types()
    # Chain: line -> payment -> orders (each references the next).
    nodes = {
        "entity.shop.orders": _node("orders", []),
        "entity.shop.payment": _node("payment", [_fk("fk_payment_orders", "entity.shop.orders")]),
        "entity.shop.line": _node("line", [_fk("fk_line_payment", "entity.shop.payment")]),
    }
    d = {
        "metadata": mt.new_metadata(),
        "project_name": "shop",
        "target_name": "dev",
        "adapter_type": "duckdb",
        "defaults": {"enforcement": "auto", "strict_constraints": False},
        "nodes": nodes,
    }
    return mt.manifest_from_dict(d)


def test_ac_sel_004_exclude_removes_matched_nodes_with_graph_operators():
    manifest = _chain_manifest()

    first = selector_engine.select(manifest, ["orders+"], ["payment"])
    assert list(first) == ["entity.shop.line", "entity.shop.orders"]

    second = selector_engine.select(manifest, None, ["+orders"])
    assert list(second) == ["entity.shop.line", "entity.shop.payment"]