# hotdocs-criterion: sha256:ced443dce2307626fe4c750f4a5c5e1065a9d93490cb3d6d91167f1ef212c89b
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


def _dependency_path(slug):
    gen = next(
        p for p in Path(dialect_bigquery.__file__).resolve().parents if p.name == "gen"
    )
    module_name = slug.replace("-", "_")
    base = gen / slug
    flat = base / (module_name + ".py")
    if flat.is_file():
        return flat, module_name
    return base / module_name / "__init__.py", module_name


def _manifest_types():
    path, module_name = _dependency_path("manifest-types")
    existing = sys.modules.get(module_name)
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file and os.path.realpath(existing_file) == os.path.realpath(str(path)):
            return existing
    return load_module(str(path), module_name)


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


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


def _node(name, columns, **extra):
    node = {
        "unique_id": "entity.shop." + name,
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
        "primary_key": None,
        "unique_keys": [],
        "foreign_keys": [],
        "checks": [],
        "indexes": [],
        "physical": {},
        "grants": [],
        "renamed_from": None,
        "original_file_path": "models/" + name + ".yml",
    }
    node.update(extra)
    return node


def _manifest():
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
        physical={
            "bigquery": {
                "partition_by": {"field": "created_at"},
                "cluster_by": ["customer_id"],
                "require_partition_filter": True,
            }
        },
    )
    d = {
        "metadata": mt.new_metadata(),
        "project_name": "shop",
        "target_name": "dev",
        "adapter_type": "bigquery",
        "defaults": {"enforcement": "auto", "strict_constraints": False},
        "nodes": {
            "entity.shop.customer": customer,
            "entity.shop.orders": orders,
        },
    }
    return mt.manifest_from_dict(d)


EXPECTED = (
    "CREATE TABLE core.orders (\n"
    "  id INT64 NOT NULL OPTIONS(description='Key'),\n"
    "  customer_id INT64,\n"
    "  created_at TIMESTAMP,\n"
    "  PRIMARY KEY (id) NOT ENFORCED,\n"
    "  CONSTRAINT fk_orders_customer FOREIGN KEY (customer_id) REFERENCES core.customer (id) NOT ENFORCED\n"
    ") PARTITION BY TIMESTAMP_TRUNC(created_at, DAY) CLUSTER BY customer_id "
    "OPTIONS(description='Orders', require_partition_filter=TRUE)"
)


def test_ac_bq_003_create_table_renders_bigquery_overrides():
    manifest = _manifest()
    d = dialect_bigquery.dialect()
    bound = d.bind(manifest)
    assert bound is d

    nodes = field(manifest, "nodes")
    orders = nodes["entity.shop.orders"]
    modes = {"pk_orders": "informational", "fk_orders_customer": "informational"}

    statements = d.create_table(orders, modes)

    assert list(statements) == [EXPECTED]