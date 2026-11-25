# hotdocs-criterion: sha256:34fe58db137b32d804808ac5e1d5d005b16e39423bb4f23557caf39af261be48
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
    here = Path(dbt_exporter.__file__).resolve()
    for p in here.parents:
        if p.name == "gen":
            return p
    # Fallback: the component lives at <root>/gen/<slug>/<module>.py or similar
    return here.parent.parent


def _dep_path(slug):
    module_name = slug.replace("-", "_")
    base = _gen_dir() / slug
    flat = base / (module_name + ".py")
    if flat.is_file():
        return flat, module_name
    return base / module_name / "__init__.py", module_name


def _load_dep(slug):
    path, module_name = _dep_path(slug)
    if not path.is_file():
        pytest.skip("dependency not found: " + slug)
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


def _node(unique_id, name, schema, columns, primary_key=None, unique_keys=None,
          foreign_keys=None, checks=None, description="", tags=None, owner=None,
          subject_area=None):
    return {
        "unique_id": unique_id,
        "resource_type": "entity",
        "package": "shop",
        "name": name,
        "database": None,
        "schema": schema,
        "source_name": None,
        "description": description,
        "subject_area": subject_area,
        "tags": tags or [],
        "owner": owner,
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


def _manifest_dict():
    customer = _node(
        "entity.shop.customer",
        "customer",
        "core",
        [
            _column("customer_id", "bigint", nullable=False, description="Customer key"),
            _column("email", "string(200)", nullable=False, classification="pii"),
            _column("status", "string(20)", accepted_values=["active", "closed"]),
        ],
        primary_key={"name": "pk_customer", "columns": ["customer_id"], "enforcement": "auto"},
        unique_keys=[{"name": "uq_customer_email", "columns": ["email"], "enforcement": "auto"}],
        description="A customer: with a colon",
        tags=["core", "pii"],
        owner="data-team",
        subject_area="crm",
    )
    orders = _node(
        "entity.shop.orders",
        "orders",
        "sales",
        [
            _column("order_id", "bigint", nullable=False),
            _column("line_no", "integer", nullable=False),
            _column("customer_id", "bigint", nullable=False),
            _column("amount", "decimal(10,2)"),
            _column("note", "string", description="yes"),
        ],
        primary_key={"name": "pk_orders", "columns": ["order_id", "line_no"], "enforcement": "auto"},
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


def _yaml_paths(files):
    return sorted(p for p in files if p.endswith(".yml") or p.endswith(".yaml"))


@pytest.mark.parametrize("contracts", [False, True])
def test_ac_dbtx_004_yaml_safe_loads_and_is_deterministic(contracts):
    yaml = pytest.importorskip("yaml")
    manifest_types = _load_dep("manifest-types")
    dialect_core = _load_dep("dialect-core")

    manifest_a = manifest_types.manifest_from_dict(_manifest_dict())
    manifest_b = manifest_types.manifest_from_dict(_manifest_dict())

    first = dbt_exporter.export(manifest_a, dialect_core.BaseDialect(), contracts=contracts)
    second = dbt_exporter.export(manifest_b, dialect_core.BaseDialect(), contracts=contracts)

    assert isinstance(first, dict)
    assert isinstance(second, dict)
    assert "sources/core.yml" in first
    assert "sources/sales.yml" in first
    if contracts:
        assert "models/core/_contracts.yml" in first
        assert "models/sales/_contracts.yml" in first

    # Byte-identical across calls with equal inputs.
    assert sorted(first) == sorted(second)
    for path in first:
        assert first[path] == second[path], path

    yaml_paths = _yaml_paths(first)
    assert yaml_paths
    for path in yaml_paths:
        loaded_first = yaml.safe_load(first[path])
        loaded_second = yaml.safe_load(second[path])
        assert isinstance(loaded_first, dict), path
        assert loaded_first.get("version") == 2, path
        assert loaded_first == loaded_second, path


def test_ac_dbtx_004_same_manifest_object_exported_twice():
    yaml = pytest.importorskip("yaml")
    manifest_types = _load_dep("manifest-types")
    dialect_core = _load_dep("dialect-core")

    manifest = manifest_types.manifest_from_dict(_manifest_dict())
    dialect = dialect_core.BaseDialect()

    first = dbt_exporter.export(manifest, dialect)
    second = dbt_exporter.export(manifest, dialect)

    assert first == second
    yaml_paths = _yaml_paths(first)
    assert yaml_paths
    for path in yaml_paths:
        assert yaml.safe_load(first[path]) == yaml.safe_load(second[path])