# hotdocs-criterion: sha256:f9bf035d097e76c9f9cf4a1ee477e318506054779e079969439d191f700f638b
"""AC-REV-006: every file produced by to_model_files validates with model-schema."""
import importlib.util
import os
import sys
from pathlib import Path

import pytest

import reverse_engineer

yaml = pytest.importorskip("yaml")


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
        p for p in Path(reverse_engineer.__file__).resolve().parents if p.name == "gen"
    )


def _dependency_path(slug):
    module_name = slug.replace("-", "_")
    base = _gen_dir() / slug
    flat = base / (module_name + ".py")
    if flat.is_file():
        return flat, module_name
    return base / module_name / "__init__.py", module_name


def load_dependency(slug):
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


def _node(name, columns, primary_key, unique_keys, foreign_keys, checks, indexes):
    return {
        "unique_id": "table.core." + name,
        "resource_type": "table",
        "package": None,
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
    customer = _node(
        "customer",
        [
            _column("customer_id", "bigint", False),
            _column("customer_code", "integer", False),
            _column("credit_limit", "integer", True),
        ],
        {"name": "pk_customer", "columns": ["customer_id"], "enforcement": "auto"},
        [
            {
                "name": "uq_customer_customer_code",
                "columns": ["customer_code"],
                "enforcement": "auto",
            }
        ],
        [],
        [
            {
                "name": "ck_customer_1",
                "expression": "credit_limit >= 0",
                "enforcement": "auto",
            }
        ],
        [],
    )
    orders = _node(
        "orders",
        [
            _column("order_id", "bigint", False),
            _column("customer_id", "bigint", False),
            _column("amount", "integer", False),
        ],
        {"name": "pk_orders", "columns": ["order_id"], "enforcement": "auto"},
        [],
        [
            {
                "name": "fk_orders_customer",
                "columns": ["customer_id"],
                "ref_unique_id": "table.core.customer",
                "referenced_columns": ["customer_id"],
                "on_delete": "no_action",
                "on_update": "no_action",
                "cardinality": "many_to_one",
                "optional": False,
                "enforcement": "auto",
            }
        ],
        [
            {
                "name": "ck_orders_1",
                "expression": "amount >= 0",
                "enforcement": "auto",
            }
        ],
        [
            {
                "name": "ix_orders_customer_id",
                "columns": ["customer_id"],
                "unique": False,
            }
        ],
    )
    data = {
        "metadata": manifest_types.new_metadata(),
        "project_name": None,
        "target_name": "dev",
        "adapter_type": "duckdb",
        "defaults": {"enforcement": "auto", "strict_constraints": False},
        "nodes": {
            customer["unique_id"]: customer,
            orders["unique_id"]: orders,
        },
    }
    return manifest_types.manifest_from_dict(data)


def test_ac_rev_006_every_file_validates_with_model_schema():
    manifest_types = load_dependency("manifest-types")
    model_schema = load_dependency("model-schema")

    catalog = _build_catalog(manifest_types)
    files = reverse_engineer.to_model_files(catalog)

    assert isinstance(files, dict)
    assert len(files) == 2, sorted(files)

    for rel_path, text in files.items():
        assert rel_path.endswith(".yml"), rel_path
        data = yaml.safe_load(text)
        issues = model_schema.validate(data)
        rendered = [
            (field(i, "pointer"), field(i, "message")) for i in list(issues)
        ]
        assert list(issues) == [], (rel_path, rendered, text)