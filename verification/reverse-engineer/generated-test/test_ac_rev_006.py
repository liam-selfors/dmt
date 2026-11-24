# hotdocs-criterion: sha256:14e365a1867efd96637e769b27cf52c1ca713acebb7e16804f4e9526f3ae989e
import importlib.util
import os
import sys
from pathlib import Path

import pytest

import reverse_engineer


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def _dependency_path(slug):
    module_name = slug.replace("-", "_")
    gen = next(p for p in Path(reverse_engineer.__file__).resolve().parents if p.name == "gen")
    base = gen / slug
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


def _column(name, type_, nullable):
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


def _node(uid, name, schema, columns, primary_key, unique_keys, foreign_keys, checks, indexes):
    return {
        "unique_id": uid,
        "resource_type": "table",
        "package": None,
        "name": name,
        "database": None,
        "schema": schema,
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
        "indexes": indexes,
        "physical": {},
        "grants": [],
        "renamed_from": None,
        "original_file_path": None,
    }


def _build_catalog(manifest_types):
    customer_uid = "table.core.customer"
    orders_uid = "table.core.orders"
    customer = _node(
        customer_uid,
        "customer",
        "core",
        [
            _column("customer_id", "bigint", False),
            _column("customer_code", "integer", False),
        ],
        {"name": "pk_customer", "columns": ["customer_id"], "enforcement": "auto"},
        [{"name": "uq_customer_customer_code", "columns": ["customer_code"], "enforcement": "auto"}],
        [],
        [],
        [],
    )
    orders = _node(
        orders_uid,
        "orders",
        "core",
        [
            _column("order_id", "bigint", False),
            _column("customer_id", "bigint", False),
            _column("amount", "integer", True),
        ],
        {"name": "pk_orders", "columns": ["order_id"], "enforcement": "auto"},
        [],
        [
            {
                "name": "fk_orders_customer",
                "columns": ["customer_id"],
                "ref_unique_id": customer_uid,
                "referenced_columns": ["customer_id"],
                "on_delete": "no_action",
                "on_update": "no_action",
                "cardinality": "many_to_one",
                "optional": False,
                "enforcement": "auto",
            }
        ],
        [{"name": "ck_orders_1", "expression": "amount >= 0", "enforcement": "auto"}],
        [{"name": "ix_orders_customer_id", "columns": ["customer_id"], "unique": False}],
    )
    data = {
        "metadata": manifest_types.new_metadata(),
        "project_name": None,
        "target_name": "dev",
        "adapter_type": "duckdb",
        "defaults": {"enforcement": "auto", "strict_constraints": False},
        "nodes": {customer_uid: customer, orders_uid: orders},
    }
    return manifest_types.manifest_from_dict(data)


def test_ac_rev_006_every_file_validates_with_model_schema():
    yaml = pytest.importorskip("yaml")
    manifest_types = _load_dependency("manifest-types")
    model_schema = _load_dependency("model-schema")

    catalog = _build_catalog(manifest_types)
    files = reverse_engineer.to_model_files(catalog)

    assert isinstance(files, dict)
    assert len(files) >= 2
    for rel_path, text in files.items():
        assert isinstance(text, str), rel_path
        data = yaml.safe_load(text)
        issues = model_schema.validate(data)
        rendered = [(field(i, "pointer"), field(i, "message")) for i in issues]
        assert list(issues) == [], (rel_path, rendered)