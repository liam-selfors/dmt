# hotdocs-criterion: sha256:4400a00ef9d9553450a19bb3c0971397af5ab109bb8ebe73130808ec17e5eb0e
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


def _manifest_types():
    gen = next(p for p in Path(dialect_bigquery.__file__).resolve().parents if p.name == "gen")
    base = gen / "manifest-types"
    flat = base / "manifest_types.py"
    path = flat if flat.is_file() else base / "manifest_types" / "__init__.py"
    existing = sys.modules.get("manifest_types")
    if existing is not None and getattr(existing, "__file__", None):
        if os.path.realpath(existing.__file__) == os.path.realpath(str(path)):
            return existing
    return load_module(str(path), "manifest_types")


def _column(name, type_, nullable=True, description=""):
    return {
        "name": name, "type": type_, "nullable": nullable, "default": None,
        "identity": False, "description": description, "classification": None,
        "tags": [], "accepted_values": None, "meta": {}, "renamed_from": None,
    }


def _node(name, columns, **extra):
    node = {
        "unique_id": "entity.shop." + name, "resource_type": "entity", "package": "shop",
        "name": name, "database": None, "schema": "core", "source_name": None,
        "description": "", "subject_area": None, "tags": [], "owner": None, "meta": {},
        "columns": columns, "primary_key": None, "unique_keys": [], "foreign_keys": [],
        "checks": [], "indexes": [], "physical": {}, "grants": [], "renamed_from": None,
        "original_file_path": "models/" + name + ".yml",
    }
    node.update(extra)
    return node


def _build_manifest():
    mt = _manifest_types()
    customer = _node("customer", [_column("id", "bigint")])
    orders = _node(
        "orders",
        [
            _column("id", "bigint", nullable=False, description="Key"),
            _column("customer_id", "bigint"),
            _column("created_at", "timestamp_tz"),
        ],
        description="Orders",
        primary_key={"name": "pk_orders", "columns": ["id"], "enforcement": "auto"},
        foreign_keys=[{
            "name": "fk_orders_customer", "columns": ["customer_id"],
            "ref_unique_id": "entity.shop.customer", "referenced_columns": ["id"],
            "on_delete": "no_action", "on_update": "no_action",
            "cardinality": "many_to_one", "optional": False, "enforcement": "auto",
        }],
        physical={"bigquery": {
            "partition_by": {"field": "created_at"},
            "cluster_by": ["customer_id"],
            "require_partition_filter": True,
        }},
    )
    d = {
        "metadata": {"dmt_schema_version": 1, "dmt_version": "0.1.0",
                     "generated_at": "2026-11-16T10:00:00Z", "invocation_id": "test"},
        "project_name": "shop", "target_name": "dev", "adapter_type": "bigquery",
        "defaults": {"enforcement": "auto", "strict_constraints": False},
        "nodes": {"entity.shop.customer": customer, "entity.shop.orders": orders},
    }
    return mt.manifest_from_dict(d)


def test_ac_bq_003_create_table_renders_bigquery_overrides():
    manifest = _build_manifest()
    d = dialect_bigquery.dialect().bind(manifest)
    orders = field(manifest, "nodes")["entity.shop.orders"]
    modes = {"pk_orders": "informational", "fk_orders_customer": "informational"}

    statements = d.create_table(orders, modes)

    expected = (
        "CREATE TABLE core.orders (\n"
        "  id INT64 NOT NULL OPTIONS(description='Key'),\n"
        "  customer_id INT64,\n"
        "  created_at TIMESTAMP,\n"
        "  PRIMARY KEY (id) NOT ENFORCED,\n"
        "  CONSTRAINT fk_orders_customer FOREIGN KEY (customer_id) REFERENCES core.customer (id) NOT ENFORCED\n"
        ") PARTITION BY TIMESTAMP_TRUNC(created_at, DAY) CLUSTER BY customer_id "
        "OPTIONS(description='Orders', require_partition_filter=TRUE)"
    )
    assert list(statements) == [expected]