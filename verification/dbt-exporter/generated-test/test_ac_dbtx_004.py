# hotdocs-criterion: sha256:70dc49247b7e529c3242fb91ded2c4cc57c81138fd93c66e33e82a8941101c15
"""AC-DBTX-004: every exported YAML file loads with yaml.safe_load and two
export calls over the same manifest give equal results (R-DBTX-004)."""

import importlib.util
import os
import sys
from pathlib import Path

import pytest

import dbt_exporter

yaml = pytest.importorskip("yaml")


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


def _column(name, type_text, nullable=True, description="", classification=None,
            accepted_values=None):
    return {
        "name": name,
        "type": type_text,
        "nullable": nullable,
        "default": None,
        "identity": False,
        "description": description,
        "classification": classification,
        "tags": [],
        "accepted_values": accepted_values,
        "meta": {},
        "renamed_from": None,
    }


def _node(name, schema, columns, description="", tags=None, owner=None,
          subject_area=None, primary_key=None, unique_keys=None, foreign_keys=None,
          checks=None):
    return {
        "unique_id": "entity.shop." + name,
        "resource_type": "entity",
        "package": "shop",
        "name": name,
        "database": None,
        "schema": schema,
        "source_name": None,
        "description": description,
        "subject_area": subject_area,
        "tags": list(tags or []),
        "owner": owner,
        "meta": {},
        "columns": columns,
        "primary_key": primary_key,
        "unique_keys": list(unique_keys or []),
        "foreign_keys": list(foreign_keys or []),
        "checks": list(checks or []),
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
            _column("email", "string(200)", nullable=False, classification="pii"),
            _column("status", "string(20)", accepted_values=["active", "closed"]),
        ],
        description="Customers: one row per customer",
        tags=["core", "crm"],
        owner="data-team",
        subject_area="crm",
        primary_key={"name": "pk_customer", "columns": ["customer_id"], "enforcement": "auto"},
        unique_keys=[{"name": "uq_customer_email", "columns": ["email"], "enforcement": "auto"}],
    )
    orders = _node(
        "orders",
        "sales",
        [
            _column("order_id", "bigint", nullable=False),
            _column("line_no", "integer", nullable=False),
            _column("customer_id", "bigint", nullable=False),
            _column("amount", "decimal(10,2)", description="Amount: 'gross' # incl. tax"),
        ],
        tags=["sales"],
        primary_key={"name": "pk_orders", "columns": ["order_id", "line_no"],
                     "enforcement": "auto"},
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
        checks=[{"name": "ck_orders_amount", "expression": "amount >= 0",
                 "enforcement": "auto"}],
    )
    return {
        "metadata": {
            "dmt_schema_version": 1,
            "dmt_version": "0.1.0a1",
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
def test_ac_dbtx_004_yaml_loads_and_export_is_deterministic(contracts):
    manifest_types = _dependency("manifest-types")
    dialect_core = _dependency("dialect-core")

    manifest = manifest_types.manifest_from_dict(_manifest_dict())
    dialect = dialect_core.BaseDialect()

    first = dbt_exporter.export(manifest, dialect, contracts=contracts)
    second = dbt_exporter.export(manifest, dialect, contracts=contracts)

    assert isinstance(first, dict)
    assert "sources/core.yml" in first
    assert "sources/sales.yml" in first

    # Both results are equal (byte-identical text per path).
    assert first == second
    assert sorted(first.keys()) == sorted(second.keys())
    for path in first:
        assert first[path] == second[path], path

    yaml_paths = [p for p in first if p.endswith(".yml") or p.endswith(".yaml")]
    assert yaml_paths
    for path in yaml_paths:
        loaded_first = yaml.safe_load(first[path])
        loaded_second = yaml.safe_load(second[path])
        assert isinstance(loaded_first, dict), path
        assert loaded_first.get("version") == 2, path
        assert loaded_first == loaded_second, path

    for schema in ("core", "sales"):
        loaded = yaml.safe_load(first["sources/" + schema + ".yml"])
        names = [field(s, "name") for s in loaded["sources"]]
        assert names == [schema]