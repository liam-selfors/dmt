# hotdocs-criterion: sha256:6bf8ffe07ed64a1ad26f68ca0819f9ec3fe656f5bd10e4d2c86f180b5c37be01
"""AC-SNOW-003: Snowflake create_table renders IDENTITY(1,1) and informational
constraints with NOT ENFORCED RELY when physical.snowflake.rely_constraints is true."""

import importlib.util
import os
import sys
from pathlib import Path

import dialect_snowflake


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
        p for p in Path(dialect_snowflake.__file__).resolve().parents if p.name == "gen"
    )


def _load_dependency(slug):
    module_name = slug.replace("-", "_")
    base = _gen_dir() / slug
    flat = base / (module_name + ".py")
    path = flat if flat.is_file() else base / module_name / "__init__.py"
    existing = sys.modules.get(module_name)
    if existing is not None and getattr(existing, "__file__", None):
        if os.path.realpath(existing.__file__) == os.path.realpath(str(path)):
            return existing
    return load_module(str(path), module_name)


def _node(unique_id, name, database, schema, columns, **extra):
    node = {
        "unique_id": unique_id,
        "resource_type": "entity",
        "package": "shop",
        "name": name,
        "database": database,
        "schema": schema,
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


def _column(name, type_text, *, nullable=True, identity=False):
    return {
        "name": name,
        "type": type_text,
        "nullable": nullable,
        "default": None,
        "identity": identity,
        "description": "",
        "classification": None,
        "tags": [],
        "accepted_values": None,
        "meta": {},
        "renamed_from": None,
    }


def _build_manifest():
    manifest_types = _load_dependency("manifest-types")

    customer = _node(
        "entity.shop.customer",
        "customer",
        "dw",
        "core",
        [_column("id", "bigint")],
    )
    orders = _node(
        "entity.shop.orders",
        "orders",
        "dw",
        "core",
        [
            _column("id", "bigint", nullable=False, identity=True),
            _column("customer_id", "bigint"),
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
        physical={"snowflake": {"rely_constraints": True}},
    )
    manifest_dict = {
        "metadata": {
            "dmt_schema_version": 1,
            "dmt_version": "0.1.0a1",
            "generated_at": "2026-11-16T10:00:00Z",
            "invocation_id": "00000000-0000-0000-0000-000000000000",
        },
        "project_name": "shop",
        "target_name": "dev",
        "adapter_type": "snowflake",
        "defaults": {"enforcement": "auto", "strict_constraints": False},
        "nodes": {
            "entity.shop.customer": customer,
            "entity.shop.orders": orders,
        },
    }
    return manifest_types.manifest_from_dict(manifest_dict)


def test_ac_snow_003_create_table_identity_and_rely_constraints():
    manifest = _build_manifest()
    d = dialect_snowflake.dialect()
    bound = d.bind(manifest)
    assert bound is d

    nodes = field(manifest, "nodes")
    orders = nodes["entity.shop.orders"]
    modes = {"pk_orders": "informational", "fk_orders_customer": "informational"}

    statements = d.create_table(orders, modes)
    statements = list(statements)

    assert len(statements) >= 2
    assert statements[0] == (
        "CREATE TABLE dw.core.orders (\n"
        "  id NUMBER(38,0) IDENTITY(1,1) NOT NULL,\n"
        "  customer_id NUMBER(38,0),\n"
        "  CONSTRAINT pk_orders PRIMARY KEY (id) NOT ENFORCED RELY,\n"
        "  CONSTRAINT fk_orders_customer FOREIGN KEY (customer_id) "
        "REFERENCES dw.core.customer (id) NOT ENFORCED RELY\n"
        ")"
    )
    assert statements[1] == "COMMENT ON TABLE dw.core.orders IS 'Orders'"