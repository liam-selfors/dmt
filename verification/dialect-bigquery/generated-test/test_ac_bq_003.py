# hotdocs-criterion: sha256:7bbd0a808f6f287182aa114e02997ac45628197f110f360d412abc78a2386a96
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


def _gen_dir():
    return next(
        p for p in Path(dialect_bigquery.__file__).resolve().parents if p.name == "gen"
    )


def _load_dependency(slug):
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


def _node(unique_id, name, columns, primary_key=None, foreign_keys=None,
          description="", physical=None):
    return {
        "unique_id": unique_id,
        "resource_type": "entity",
        "package": "shop",
        "name": name,
        "database": None,
        "schema": "core",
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
        "physical": physical or {},
        "grants": [],
        "renamed_from": None,
        "original_file_path": "models/" + name + ".yml",
    }


def _manifest_dict():
    customer = _node(
        "entity.shop.customer",
        "customer",
        [_column("id", "bigint")],
    )
    orders = _node(
        "entity.shop.orders",
        "orders",
        [
            _column("id", "bigint", nullable=False, description="Key"),
            _column("customer_id", "bigint"),
            _column("created_at", "timestamp_tz"),
        ],
        primary_key={"name": "pk_orders", "columns": ["id"], "enforcement": "auto"},
        foreign_keys=[
            {
                "name": "fk_orders_customer",
                "columns": ["customer_id"],
                "ref_unique_id": "entity.shop.customer",
                "referenced_columns": ["id"],
                "on_delete": "no_action",
                "on_update": "no_action",
                "cardinality": "many_to_one",
                "optional": False,
                "enforcement": "auto",
            }
        ],
        description="Orders",
        physical={
            "bigquery": {
                "partition_by": {"field": "created_at"},
                "cluster_by": ["customer_id"],
                "require_partition_filter": True,
            }
        },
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
        "adapter_type": "bigquery",
        "defaults": {"enforcement": "auto", "strict_constraints": False},
        "nodes": {
            "entity.shop.customer": customer,
            "entity.shop.orders": orders,
        },
    }


def test_ac_bq_003_create_table_with_options_partition_cluster_and_informational_keys():
    manifest_types = _load_dependency("manifest-types")
    manifest = manifest_types.manifest_from_dict(_manifest_dict())

    d = dialect_bigquery.dialect().bind(manifest)

    nodes = field(manifest, "nodes")
    orders = nodes["entity.shop.orders"]

    modes = {"pk_orders": "informational", "fk_orders_customer": "informational"}
    statements = d.create_table(orders, modes)

    expected = (
        "CREATE TABLE core.orders (\n"
        "  id INT64 NOT NULL OPTIONS(description='Key'),\n"
        "  customer_id INT64,\n"
        "  created_at TIMESTAMP,\n"
        "  PRIMARY KEY (id) NOT ENFORCED,\n"
        "  CONSTRAINT fk_orders_customer FOREIGN KEY (customer_id) "
        "REFERENCES core.customer (id) NOT ENFORCED\n"
        ") PARTITION BY TIMESTAMP_TRUNC(created_at, DAY) CLUSTER BY customer_id "
        "OPTIONS(description='Orders', require_partition_filter=TRUE)"
    )

    assert list(statements) == [expected]