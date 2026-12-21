# hotdocs-criterion: sha256:3cd58e41ed92ce629ac3e3c5522d8cfb7d685c537799806c7fd8f2d484cf57b1
import importlib.util
import os
import sys
from pathlib import Path

import dialect_bigquery


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _gen_dir():
    return next(
        p for p in Path(dialect_bigquery.__file__).resolve().parents if p.name == "gen"
    )


def _dep_path(slug):
    base = _gen_dir() / slug
    module_name = slug.replace("-", "_")
    flat = base / (module_name + ".py")
    if flat.is_file():
        return flat, module_name
    return base / module_name / "__init__.py", module_name


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def _load_dep(slug):
    path, module_name = _dep_path(slug)
    existing = sys.modules.get(module_name)
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file and os.path.realpath(existing_file) == os.path.realpath(str(path)):
            return existing
    return load_module(str(path), module_name)


def _node_dict(unique_id, name, columns, primary_key=None, unique_keys=None,
               foreign_keys=None, checks=None):
    return {
        "unique_id": unique_id,
        "resource_type": "entity",
        "package": "shop",
        "name": name,
        "database": "my-proj",
        "schema": "core",
        "source_name": None,
        "description": "",
        "subject_area": None,
        "tags": [],
        "owner": None,
        "meta": {},
        "columns": columns,
        "primary_key": primary_key,
        "unique_keys": unique_keys or [],
        "foreign_keys": foreign_keys or [],
        "checks": checks or [],
        "indexes": [],
        "physical": {},
        "grants": [],
        "renamed_from": None,
        "original_file_path": "models/" + name + ".yml",
    }


def _column(name, type_text, nullable=False):
    return {
        "name": name,
        "type": type_text,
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


def _manifest():
    manifest_types = _load_dep("manifest-types")
    orders = _node_dict(
        "entity.shop.orders",
        "orders",
        [
            _column("order_id", "bigint"),
            _column("order_ref", "string"),
            _column("customer_id", "bigint"),
            _column("amount", "decimal(10,2)"),
        ],
        primary_key={"name": "pk_orders", "columns": ["order_id"], "enforcement": "auto"},
        unique_keys=[{"name": "uq_orders_ref", "columns": ["order_ref"], "enforcement": "auto"}],
        foreign_keys=[{
            "name": "fk_orders_customer",
            "columns": ["customer_id"],
            "ref_unique_id": "entity.shop.customer",
            "referenced_columns": ["customer_id"],
            "on_delete": "no_action",
            "on_update": "no_action",
            "cardinality": "many_to_one",
            "optional": False,
            "enforcement": "auto",
        }],
        checks=[{"name": "ck_orders_1", "expression": "amount >= 0", "enforcement": "auto"}],
    )
    customer = _node_dict(
        "entity.shop.customer",
        "customer",
        [_column("customer_id", "bigint")],
        primary_key={"name": "pk_customer", "columns": ["customer_id"], "enforcement": "auto"},
    )
    d = {
        "metadata": manifest_types.new_metadata(),
        "project_name": "shop",
        "target_name": "dev",
        "adapter_type": "bigquery",
        "defaults": {"enforcement": "auto", "strict_constraints": False},
        "nodes": {
            "entity.shop.orders": orders,
            "entity.shop.customer": customer,
        },
    }
    return manifest_types.manifest_from_dict(d)


def test_ac_bq_001_auto_modes_and_backtick_relation():
    dialect_core = _load_dep("dialect-core")
    manifest = _manifest()
    nodes = field(manifest, "nodes")
    orders = nodes["entity.shop.orders"]

    d = dialect_bigquery.dialect()
    bound = d.bind(manifest)
    assert bound is d

    resolved = dialect_core.resolve_enforcement(orders, field(d, "capabilities"))
    modes = field(resolved, "modes")

    assert modes["pk_orders"] == "informational"
    assert modes["uq_orders_ref"] == "test"
    assert modes["fk_orders_customer"] == "informational"
    assert modes["ck_orders_1"] == "test"
    assert [
        modes["pk_orders"],
        modes["uq_orders_ref"],
        modes["fk_orders_customer"],
        modes["ck_orders_1"],
    ] == ["informational", "test", "informational", "test"]

    assert d.relation(orders) == "`my-proj`.core.orders"