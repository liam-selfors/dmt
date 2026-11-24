# hotdocs-criterion: sha256:2c2209e0cd9f2f4fbb26b29961d402802d084e74b912c641204689d62ce1107c
import importlib.util
import os
import sys
from pathlib import Path

import dialect_tsql


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _gen_dir():
    return next(p for p in Path(dialect_tsql.__file__).resolve().parents if p.name == "gen")


def _load_manifest_types():
    base = _gen_dir() / "manifest-types"
    flat = base / "manifest_types.py"
    path = flat if flat.is_file() else base / "manifest_types" / "__init__.py"
    existing = sys.modules.get("manifest_types")
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file and os.path.realpath(existing_file) == os.path.realpath(str(path)):
            return existing
    return load_module(str(path), "manifest_types")


def _column(name, type_text, nullable):
    return {
        "name": name, "type": type_text, "nullable": nullable, "default": None,
        "identity": False, "description": "", "classification": None, "tags": [],
        "accepted_values": None, "meta": {}, "renamed_from": None,
    }


def _node(unique_id, name, columns, primary_key, unique_keys, foreign_keys):
    return {
        "unique_id": unique_id, "resource_type": "entity", "package": "shop",
        "name": name, "database": None, "schema": "core", "source_name": None,
        "description": "", "subject_area": None, "tags": [], "owner": None, "meta": {},
        "columns": columns, "primary_key": primary_key, "unique_keys": unique_keys,
        "foreign_keys": foreign_keys, "checks": [], "indexes": [], "physical": {},
        "grants": [], "renamed_from": None,
        "original_file_path": "models/" + name + ".yml",
    }


def _build_manifest():
    customer = _node(
        "entity.shop.customer", "customer",
        [_column("id", "bigint", False)],
        {"name": "pk_customer", "columns": ["id"], "enforcement": "auto"},
        [], [],
    )
    orders = _node(
        "entity.shop.orders", "orders",
        [_column("id", "bigint", False), _column("customer_id", "bigint", True)],
        {"name": "pk_orders", "columns": ["id"], "enforcement": "auto"},
        [{"name": "uq_orders_customer_id", "columns": ["customer_id"], "enforcement": "auto"}],
        [{
            "name": "fk_orders_customer", "columns": ["customer_id"],
            "ref_unique_id": "entity.shop.customer", "referenced_columns": ["id"],
            "on_delete": "no_action", "on_update": "no_action",
            "cardinality": "many_to_one", "optional": False, "enforcement": "auto",
        }],
    )
    return {
        "metadata": {"dmt_schema_version": 1, "dmt_version": "0.1.0",
                     "generated_at": "2026-11-16T10:00:00Z", "invocation_id": "test"},
        "project_name": "shop", "target_name": "dev", "adapter_type": "fabric",
        "defaults": {"enforcement": "auto", "strict_constraints": False},
        "nodes": {"entity.shop.customer": customer, "entity.shop.orders": orders},
    }


def test_fabric_create_table_moves_constraints_to_alter_statements():
    mt = _load_manifest_types()
    manifest = mt.manifest_from_dict(_build_manifest())
    orders = field(manifest, "nodes")["entity.shop.orders"]

    d = dialect_tsql.dialect("fabric")
    bound = d.bind(manifest)
    if bound is not None:
        d = bound

    modes = {
        "pk_orders": "informational",
        "uq_orders_customer_id": "informational",
        "fk_orders_customer": "informational",
    }
    stmts = d.create_table(orders, modes)
    assert isinstance(stmts, list)
    assert len(stmts) >= 4

    create = stmts[0]
    lines = create.split("\n")
    assert lines[0] == "CREATE TABLE core.orders ("
    assert lines[-1].startswith(")")
    items = [line.strip().rstrip(",") for line in lines[1:-1]]
    assert len(items) == 2, items
    assert items[0].startswith("id ")
    assert items[1].startswith("customer_id ")
    for item in items:
        assert "CONSTRAINT" not in item
    for forbidden in ("PRIMARY KEY", "UNIQUE", "FOREIGN KEY", "REFERENCES"):
        assert forbidden not in create

    expected = [
        "ALTER TABLE core.orders ADD CONSTRAINT pk_orders PRIMARY KEY NONCLUSTERED (id) NOT ENFORCED",
        "ALTER TABLE core.orders ADD CONSTRAINT uq_orders_customer_id UNIQUE NONCLUSTERED (customer_id) NOT ENFORCED",
        "ALTER TABLE core.orders ADD CONSTRAINT fk_orders_customer FOREIGN KEY (customer_id) REFERENCES core.customer (id) NOT ENFORCED",
    ]
    assert stmts[1:4] == expected
    for s in stmts[4:]:
        assert "ADD CONSTRAINT" not in s