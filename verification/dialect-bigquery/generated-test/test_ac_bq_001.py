# hotdocs-criterion: sha256:840b02975fcb38e9742fb5d9e9211721d3c3605491d2f4496b2e99e175b7b0fd
import importlib.util
import os
import sys
from pathlib import Path

import dialect_bigquery


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _gen_dir():
    return next(p for p in Path(dialect_bigquery.__file__).resolve().parents if p.name == "gen")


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


def _key(name, columns):
    return {"name": name, "columns": list(columns), "enforcement": "auto"}


def _column(name, type_text, nullable):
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


def _node(name, columns, primary_key, unique_keys, foreign_keys, checks):
    return {
        "unique_id": "entity.shop." + name,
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
        "unique_keys": unique_keys,
        "foreign_keys": foreign_keys,
        "checks": checks,
        "indexes": [],
        "physical": {},
        "grants": [],
        "renamed_from": None,
        "original_file_path": "models/" + name + ".yml",
    }


def _manifest_dict():
    customer = _node(
        "customer",
        [_column("customer_id", "bigint", False)],
        _key("pk_customer", ["customer_id"]),
        [],
        [],
        [],
    )
    orders = _node(
        "orders",
        [
            _column("order_id", "bigint", False),
            _column("order_ref", "string", False),
            _column("customer_id", "bigint", False),
            _column("amount", "decimal(10,2)", True),
        ],
        _key("pk_orders", ["order_id"]),
        [_key("uq_orders_ref", ["order_ref"])],
        [
            {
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
        ],
        [{"name": "ck_orders_1", "expression": "amount >= 0", "enforcement": "auto"}],
    )
    return {
        "metadata": {
            "dmt_schema_version": 1,
            "dmt_version": "0.1.0",
            "generated_at": "2026-11-16T10:00:00Z",
            "invocation_id": "00000000-0000-0000-0000-000000000000",
        },
        "project_name": "shop",
        "target_name": "dev",
        "adapter_type": "bigquery",
        "defaults": {"enforcement": "auto", "strict_constraints": False},
        "nodes": {
            "entity.shop.orders": orders,
            "entity.shop.customer": customer,
        },
    }


def test_ac_bq_001_enforcement_modes_and_relation():
    manifest_types = _dependency("manifest-types")
    dialect_core = _dependency("dialect-core")

    manifest = manifest_types.manifest_from_dict(_manifest_dict())

    d = dialect_bigquery.dialect()
    bound = d.bind(manifest)
    assert bound is d

    orders = field(field(manifest, "nodes"), "entity.shop.orders") if isinstance(
        field(manifest, "nodes"), dict
    ) is False else field(manifest, "nodes")["entity.shop.orders"]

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