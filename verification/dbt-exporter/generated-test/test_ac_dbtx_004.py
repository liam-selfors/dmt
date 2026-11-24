# hotdocs-criterion: sha256:f43a77af9082a3f6fdff4d568a45d9f74d12a6733ed24c39c0948d0ae7240cf7
import importlib.util
import os
import sys
from pathlib import Path

import pytest

import dbt_exporter


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _gen_dir():
    return next(p for p in Path(dbt_exporter.__file__).resolve().parents if p.name == "gen")


def _dep(slug):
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


def _column(name, type_text, nullable=True, description=""):
    return {
        "name": name,
        "type": type_text,
        "nullable": nullable,
        "default": None,
        "identity": False,
        "description": description,
        "classification": None,
        "tags": [],
        "accepted_values": None,
        "meta": {},
        "renamed_from": None,
    }


def _node(name, schema, columns, primary_key=None, foreign_keys=None, description=""):
    return {
        "unique_id": "entity.shop." + name,
        "resource_type": "entity",
        "package": "shop",
        "name": name,
        "database": None,
        "schema": schema,
        "source_name": None,
        "description": description,
        "subject_area": None,
        "tags": [],
        "owner": None,
        "meta": {},
        "columns": columns,
        "primary_key": primary_key,
        "unique_keys": [],
        "foreign_keys": foreign_keys or [],
        "checks": [],
        "indexes": [],
        "physical": {},
        "grants": [],
        "renamed_from": None,
        "original_file_path": "models/" + name + ".yml",
    }


def _manifest_dict():
    customer = _node(
        "customer",
        "core",
        [
            _column("customer_id", "bigint", nullable=False, description="Customer key"),
            _column("email", "string(200)"),
        ],
        primary_key={"name": "pk_customer", "columns": ["customer_id"], "enforcement": "auto"},
        description="Customers: one row each",
    )
    orders = _node(
        "orders",
        "sales",
        [
            _column("order_id", "bigint", nullable=False),
            _column("customer_id", "bigint", nullable=False),
            _column("amount", "decimal(12,2)"),
        ],
        primary_key={"name": "pk_orders", "columns": ["order_id"], "enforcement": "auto"},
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
        "adapter_type": "duckdb",
        "defaults": {"enforcement": "auto", "strict_constraints": False},
        "nodes": {
            "entity.shop.customer": customer,
            "entity.shop.orders": orders,
        },
    }


@pytest.mark.parametrize("contracts", [False, True])
def test_export_twice_loads_with_safe_load_and_is_equal(contracts):
    yaml = pytest.importorskip("yaml")

    manifest_types = _dep("manifest-types")
    dialect_core = _dep("dialect-core")

    m1 = manifest_types.manifest_from_dict(_manifest_dict())
    m2 = manifest_types.manifest_from_dict(_manifest_dict())

    first = dbt_exporter.export(m1, dialect_core.BaseDialect(), contracts=contracts)
    second = dbt_exporter.export(m2, dialect_core.BaseDialect(), contracts=contracts)
    third = dbt_exporter.export(m1, dialect_core.BaseDialect(), contracts=contracts)

    assert isinstance(first, dict)
    assert "sources/core.yml" in first
    assert "sources/sales.yml" in first

    yaml_paths = [p for p in first if p.endswith(".yml") or p.endswith(".yaml")]
    assert yaml_paths
    for path in yaml_paths:
        text = first[path]
        assert isinstance(text, str)
        loaded = yaml.safe_load(text)
        assert isinstance(loaded, dict), path
        assert loaded.get("version") == 2, path

    for result in (second, third):
        for path in result:
            if path.endswith(".yml") or path.endswith(".yaml"):
                yaml.safe_load(result[path])

    assert first == second
    assert first == third
    for path in first:
        assert first[path].encode("utf-8") == second[path].encode("utf-8")