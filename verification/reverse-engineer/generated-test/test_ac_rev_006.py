# hotdocs-criterion: sha256:69040d84041fd969d678ea70b93b50c5934fc0b8997d47890651f89503a1818d
import importlib.util
import sys
from pathlib import Path

import yaml

import reverse_engineer


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _gen_dir():
    return next(
        p for p in Path(reverse_engineer.__file__).resolve().parents if p.name == "gen"
    )


def _load_dependency(slug):
    module_name = slug.replace("-", "_")
    base = _gen_dir() / slug
    flat = base / (module_name + ".py")
    path = flat if flat.is_file() else base / module_name / "__init__.py"
    return load_module(str(path), module_name)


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


def _node(unique_id, name, schema, columns, primary_key, unique_keys=None,
          foreign_keys=None, checks=None, indexes=None):
    return {
        "unique_id": unique_id,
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
    customer = _node(
        "table.main.customer",
        "customer",
        "main",
        [
            _column("customer_id", "bigint", nullable=False),
            _column("code", "integer", nullable=False),
        ],
        {"name": "pk_customer", "columns": ["customer_id"], "enforcement": "auto"},
        unique_keys=[
            {"name": "uq_customer_code", "columns": ["code"], "enforcement": "auto"}
        ],
    )
    orders = _node(
        "table.main.orders",
        "orders",
        "main",
        [
            _column("order_id", "bigint", nullable=False),
            _column("customer_id", "bigint", nullable=False),
            _column("amount", "integer", nullable=True),
        ],
        {"name": "pk_orders", "columns": ["order_id"], "enforcement": "auto"},
        foreign_keys=[
            {
                "name": "fk_orders_customer",
                "columns": ["customer_id"],
                "ref_unique_id": "table.main.customer",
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
            {"name": "ix_orders_customer_id", "columns": ["customer_id"], "unique": False}
        ],
    )
    data = {
        "metadata": manifest_types.new_metadata(),
        "project_name": None,
        "target_name": "dev",
        "adapter_type": "duckdb",
        "defaults": {"enforcement": "auto", "strict_constraints": False},
        "nodes": {
            "table.main.customer": customer,
            "table.main.orders": orders,
        },
    }
    return manifest_types.manifest_from_dict(data)


def test_every_produced_file_validates_with_model_schema():
    manifest_types = _load_dependency("manifest-types")
    model_schema = _load_dependency("model-schema")

    catalog = _catalog(manifest_types)
    files = reverse_engineer.to_model_files(catalog)

    assert isinstance(files, dict)
    assert set(files) == {"main/customer.yml", "main/orders.yml"}

    for path, text in files.items():
        assert isinstance(text, str), path
        data = yaml.safe_load(text)
        issues = model_schema.validate(data)
        rendered = [
            (field(issue, "pointer"), field(issue, "message")) for issue in issues
        ]
        assert issues == [], (path, rendered, text)