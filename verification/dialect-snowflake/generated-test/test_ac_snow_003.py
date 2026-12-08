# hotdocs-criterion: sha256:44ede6d66aa961f4878352966f7fb17cf3b2b5abeadeec3a45975ac3abb51c52
"""AC-SNOW-003: Snowflake create_table renders IDENTITY(1,1) and NOT ENFORCED RELY
constraints for informational modes when physical.snowflake.rely_constraints is true."""

import importlib.util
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


def _load_manifest_types():
    gen = next(
        p for p in Path(dialect_snowflake.__file__).resolve().parents if p.name == "gen"
    )
    base = gen / "manifest-types"
    flat = base / "manifest_types.py"
    path = flat if flat.is_file() else base / "manifest_types" / "__init__.py"
    existing = sys.modules.get("manifest_types")
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file and Path(existing_file).resolve() == path.resolve():
            return existing
    return load_module(str(path), "manifest_types")


def _column(name, type_, *, nullable=True, identity=False):
    return {
        "name": name,
        "type": type_,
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


def _node(unique_id, name, *, database, schema, columns, description="",
          primary_key=None, foreign_keys=None, physical=None):
    return {
        "unique_id": unique_id,
        "resource_type": "entity",
        "package": "shop",
        "name": name,
        "database": database,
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
        "physical": physical or {},
        "grants": [],
        "renamed_from": None,
        "original_file_path": "models/" + name + ".yml",
    }


def _manifest_dict():
    customer = _node(
        "entity.shop.customer",
        "customer",
        database="dw",
        schema="core",
        columns=[_column("id", "bigint")],
    )
    orders = _node(
        "entity.shop.orders",
        "orders",
        database="dw",
        schema="core",
        description="Orders",
        columns=[
            _column("id", "bigint", nullable=False, identity=True),
            _column("customer_id", "bigint"),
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
        physical={"snowflake": {"rely_constraints": True}},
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
        "adapter_type": "snowflake",
        "defaults": {"enforcement": "auto", "strict_constraints": False},
        "nodes": {
            "entity.shop.customer": customer,
            "entity.shop.orders": orders,
        },
    }


def test_ac_snow_003_create_table_identity_and_rely_constraints():
    manifest_types = _load_manifest_types()
    manifest = manifest_types.manifest_from_dict(_manifest_dict())
    orders = field(manifest, "nodes")["entity.shop.orders"]

    d = dialect_snowflake.dialect()
    bound = d.bind(manifest)
    assert bound is d

    modes = {
        "pk_orders": "informational",
        "fk_orders_customer": "informational",
    }
    statements = d.create_table(orders, modes)

    assert len(statements) >= 2, statements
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