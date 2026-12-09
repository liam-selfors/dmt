# hotdocs-criterion: sha256:28618c0fa9af4c2c1124ad08b507825ad6cef84cdd727e6cba207e7f1e8828ef
import importlib.util
import os
import sys
from pathlib import Path

import dialect_redshift


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def _gen_dir():
    return next(
        p for p in Path(dialect_redshift.__file__).resolve().parents if p.name == "gen"
    )


def _dependency_path(slug):
    module_name = slug.replace("-", "_")
    base = _gen_dir() / slug
    flat = base / (module_name + ".py")
    if flat.is_file():
        return flat, module_name
    return base / module_name / "__init__.py", module_name


def _load_dependency(slug):
    path, module_name = _dependency_path(slug)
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
        "database": None,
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


def test_ac_rs_001_auto_constraints_resolve_to_redshift_defaults():
    d = dialect_redshift.dialect()

    # Load dependencies after the dialect so the shared copies are reused.
    dialect_core = _load_dependency("dialect-core")
    manifest_types = _load_dependency("manifest-types")

    customer = _node_dict(
        "entity.shop.customer",
        "customer",
        [_column("customer_id", "bigint")],
        primary_key={"name": "pk_customer", "columns": ["customer_id"], "enforcement": "auto"},
    )
    orders = _node_dict(
        "entity.shop.orders",
        "orders",
        [
            _column("order_id", "bigint"),
            _column("order_code", "string(20)"),
            _column("customer_id", "bigint"),
            _column("amount", "decimal(12,2)", nullable=True),
        ],
        primary_key={"name": "pk_orders", "columns": ["order_id"], "enforcement": "auto"},
        unique_keys=[
            {"name": "uq_orders_code", "columns": ["order_code"], "enforcement": "auto"}
        ],
        foreign_keys=[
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
        checks=[
            {"name": "ck_orders_amount", "expression": "amount >= 0", "enforcement": "auto"}
        ],
    )
    manifest = manifest_types.manifest_from_dict(
        {
            "metadata": {
                "dmt_schema_version": 1,
                "dmt_version": "0.1.0",
                "generated_at": "2026-11-16T10:00:00Z",
                "invocation_id": "test",
            },
            "project_name": "shop",
            "target_name": "dev",
            "adapter_type": "redshift",
            "defaults": {"enforcement": "auto", "strict_constraints": False},
            "nodes": {
                "entity.shop.customer": customer,
                "entity.shop.orders": orders,
            },
        }
    )
    node = field(manifest, "nodes")["entity.shop.orders"]

    resolved = dialect_core.resolve_enforcement(node, field(d, "capabilities"))
    modes = dict(field(resolved, "modes"))

    assert modes == {
        "pk_orders": "informational",
        "uq_orders_code": "informational",
        "fk_orders_customer": "informational",
        "ck_orders_amount": "test",
    }