# hotdocs-criterion: sha256:3ca95a5e277751b06d94f5ce2333615145ca43f0b790add38fc9308692535330
"""AC-REV-006: every file produced by to_model_files validates with model-schema."""

import importlib.util
import sys
from pathlib import Path

import pytest

import reverse_engineer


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
        if existing_file and Path(existing_file).resolve() == path.resolve():
            return existing
    return load_module(str(path), module_name)


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _column(name, type_, nullable=True):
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


def _node(uid, name, schema, columns, primary_key=None, unique_keys=None,
          foreign_keys=None, checks=None, indexes=None):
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
        "unique_keys": unique_keys or [],
        "foreign_keys": foreign_keys or [],
        "checks": checks or [],
        "indexes": indexes or [],
        "physical": {},
        "grants": [],
        "renamed_from": None,
        "original_file_path": None,
    }


def _catalog(manifest_types):
    customer_uid = "table.main.customer"
    orders_uid = "table.main.orders"
    customer = _node(
        customer_uid,
        "customer",
        "main",
        [
            _column("customer_id", "bigint", nullable=False),
            _column("email", "varchar(200)", nullable=False),
            _column("name", "varchar(100)"),
        ],
        primary_key={
            "name": "pk_customer",
            "columns": ["customer_id"],
            "enforcement": "auto",
        },
        unique_keys=[
            {"name": "uq_customer_email", "columns": ["email"], "enforcement": "auto"}
        ],
        indexes=[
            {"name": "ix_customer_name", "columns": ["name"], "unique": False}
        ],
    )
    orders = _node(
        orders_uid,
        "orders",
        "main",
        [
            _column("order_id", "bigint", nullable=False),
            _column("customer_id", "bigint", nullable=False),
            _column("amount", "decimal(12,2)", nullable=False),
        ],
        primary_key={
            "name": "pk_orders",
            "columns": ["order_id"],
            "enforcement": "auto",
        },
        foreign_keys=[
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
        checks=[
            {"name": "ck_orders_1", "expression": "amount >= 0", "enforcement": "auto"}
        ],
        indexes=[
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
        "nodes": {customer_uid: customer, orders_uid: orders},
    }
    return manifest_types.manifest_from_dict(data)


def test_ac_rev_006_every_file_validates_with_model_schema():
    yaml = pytest.importorskip("yaml")
    manifest_types = load_dependency("manifest-types")
    model_schema = load_dependency("model-schema")

    catalog = _catalog(manifest_types)
    files = reverse_engineer.to_model_files(catalog)

    assert isinstance(files, dict)
    assert "main/customer.yml" in files
    assert "main/orders.yml" in files

    for rel_path, text in files.items():
        data = yaml.safe_load(text)
        issues = model_schema.validate(data)
        rendered = [
            (field(i, "pointer"), field(i, "message")) for i in list(issues)
        ]
        assert list(issues) == [], (rel_path, rendered)