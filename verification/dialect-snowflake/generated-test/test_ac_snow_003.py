# hotdocs-criterion: sha256:20b8b3d9f3dd743904afd75bce5902472e29bec530a57e061fd92cb14f6bbe57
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


def _manifest_types():
    base = _gen_dir() / "manifest-types"
    flat = base / "manifest_types.py"
    path = flat if flat.is_file() else base / "manifest_types" / "__init__.py"
    existing = sys.modules.get("manifest_types")
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file and os.path.realpath(existing_file) == os.path.realpath(str(path)):
            return existing
    return load_module(str(path), "manifest_types")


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


def _node(unique_id, name, *, database, schema, columns, primary_key=None,
          foreign_keys=None, description="", physical=None):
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


def test_ac_snow_003_create_table_informational_rely_constraints():
    d = dialect_snowflake.dialect()
    mt = _manifest_types()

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
        columns=[
            _column("id", "bigint", nullable=False, identity=True),
            _column("customer_id", "bigint"),
        ],
        primary_key={"name": "pk_orders", "columns": ["id"], "enforcement": "informational"},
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
                "enforcement": "informational",
            }
        ],
        description="Orders",
        physical={"snowflake": {"rely_constraints": True}},
    )

    manifest = mt.manifest_from_dict(
        {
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
    )

    bound = d.bind(manifest)
    assert bound is d

    orders_node = field(manifest, "nodes")["entity.shop.orders"]
    modes = {"pk_orders": "informational", "fk_orders_customer": "informational"}

    statements = d.create_table(orders_node, modes)

    assert isinstance(statements, list)
    assert len(statements) >= 2
    expected_create = (
        "CREATE TABLE dw.core.orders (\n"
        "  id NUMBER(38,0) IDENTITY(1,1) NOT NULL,\n"
        "  customer_id NUMBER(38,0),\n"
        "  CONSTRAINT pk_orders PRIMARY KEY (id) NOT ENFORCED RELY,\n"
        "  CONSTRAINT fk_orders_customer FOREIGN KEY (customer_id) "
        "REFERENCES dw.core.customer (id) NOT ENFORCED RELY\n"
        ")"
    )
    assert statements[0] == expected_create
    assert statements[1] == "COMMENT ON TABLE dw.core.orders IS 'Orders'"