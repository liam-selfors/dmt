# hotdocs-criterion: sha256:122dc1ba993ec854d364114bab304d6995144e3f4f93317d9453d2383316bb8d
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


def _gen_dir():
    return next(
        p for p in Path(selector_engine.__file__).resolve().parents if p.name == "gen"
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


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _fk(name, ref_name):
    return {
        "name": name,
        "columns": [ref_name + "_id"],
        "ref_unique_id": "entity.shop." + ref_name,
        "referenced_columns": [ref_name + "_id"],
        "on_delete": "no_action",
        "on_update": "no_action",
        "cardinality": "many_to_one",
        "optional": False,
        "enforcement": "auto",
    }


def _node(name, refs):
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
        "foreign_keys": [_fk("fk_" + name + "_" + r, r) for r in refs],
        "checks": [],
        "indexes": [],
        "physical": {},
        "grants": [],
        "renamed_from": None,
        "original_file_path": "models/" + name + ".yml",
    }


def _build_manifest():
    manifest_types = _load_dep("manifest-types")
    nodes = {
        "entity.shop.customer": _node("customer", []),
        "entity.shop.orders": _node("orders", ["customer"]),
        "entity.shop.line": _node("line", ["orders"]),
        "entity.shop.payment": _node("payment", ["orders"]),
    }
    d = {
        "metadata": manifest_types.new_metadata(),
        "project_name": "shop",
        "target_name": "dev",
        "adapter_type": "duckdb",
        "defaults": {"enforcement": "auto", "strict_constraints": False},
        "nodes": nodes,
    }
    return manifest_types.manifest_from_dict(d)


CUSTOMER = "entity.shop.customer"
ORDERS = "entity.shop.orders"
LINE = "entity.shop.line"
PAYMENT = "entity.shop.payment"


def test_ac_sel_003_graph_operators():
    manifest = _build_manifest()

    assert selector_engine.select(manifest, ["+orders"]) == sorted([CUSTOMER, ORDERS])
    assert selector_engine.select(manifest, ["orders+"]) == sorted(
        [LINE, ORDERS, PAYMENT]
    )
    assert selector_engine.select(manifest, ["1+line"]) == sorted([LINE, ORDERS])
    assert selector_engine.select(manifest, ["customer+1"]) == sorted(
        [CUSTOMER, ORDERS]
    )
    assert selector_engine.select(manifest, ["@customer"]) == sorted(
        [CUSTOMER, LINE, ORDERS, PAYMENT]
    )