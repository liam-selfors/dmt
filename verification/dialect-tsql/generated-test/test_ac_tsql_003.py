# hotdocs-criterion: sha256:4e1a5378dd0d34f2967ec55e807f2e1a205ea7d2a4291d214ebc7ae33bf89d4c
import importlib.util
import sys
from pathlib import Path

import dialect_tsql


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _load_dependency(slug):
    module_name = slug.replace("-", "_")
    gen = next(p for p in Path(dialect_tsql.__file__).resolve().parents if p.name == "gen")
    base = gen / slug
    flat = base / (module_name + ".py")
    path = flat if flat.is_file() else base / module_name / "__init__.py"
    existing = sys.modules.get(module_name)
    if existing is not None and getattr(existing, "__file__", None):
        try:
            if Path(existing.__file__).resolve() == path.resolve():
                return existing
        except OSError:
            pass
    return load_module(str(path), module_name)


def _column(name, type_, nullable=True, default=None, identity=False):
    return {
        "name": name,
        "type": type_,
        "nullable": nullable,
        "default": default,
        "identity": identity,
        "description": "",
        "classification": None,
        "tags": [],
        "accepted_values": None,
        "meta": {},
        "renamed_from": None,
    }


def _node(name, columns, primary_key=None, foreign_keys=None):
    return {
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


def test_create_table_native_sqlserver():
    mt = _load_dependency("manifest-types")

    customer = _node("customer", [_column("id", "bigint")])
    orders = _node(
        "orders",
        [
            _column("id", "bigint", nullable=False, identity=True),
            _column("flag", "boolean", default="true"),
            _column("customer_id", "bigint"),
        ],
        primary_key={"name": "pk_orders", "columns": ["id"], "enforcement": "auto"},
        foreign_keys=[
            {
                "name": "fk_orders_customer",
                "columns": ["customer_id"],
                "ref_unique_id": "entity.shop.customer",
                "referenced_columns": ["id"],
                "on_delete": "cascade",
                "on_update": "no_action",
                "cardinality": "many_to_one",
                "optional": False,
                "enforcement": "auto",
            }
        ],
    )
    manifest_dict = {
        "metadata": {
            "dmt_schema_version": 1,
            "dmt_version": "0.1.0",
            "generated_at": "2026-11-16T10:00:00Z",
            "invocation_id": "test-invocation",
        },
        "project_name": "shop",
        "target_name": "dev",
        "adapter_type": "sqlserver",
        "defaults": {"enforcement": "auto", "strict_constraints": False},
        "nodes": {
            "entity.shop.customer": customer,
            "entity.shop.orders": orders,
        },
    }
    manifest = mt.manifest_from_dict(manifest_dict)
    nodes = field(manifest, "nodes")
    orders_node = nodes["entity.shop.orders"]

    d = dialect_tsql.dialect()
    bound = d.bind(manifest)
    assert bound is d

    modes = {"pk_orders": "native", "fk_orders_customer": "native"}
    statements = d.create_table(orders_node, modes)

    expected = (
        "CREATE TABLE core.orders (\n"
        "  id BIGINT IDENTITY(1,1) NOT NULL,\n"
        "  flag BIT CONSTRAINT df_orders_flag DEFAULT 1 NULL,\n"
        "  customer_id BIGINT NULL,\n"
        "  CONSTRAINT pk_orders PRIMARY KEY (id),\n"
        "  CONSTRAINT fk_orders_customer FOREIGN KEY (customer_id) "
        "REFERENCES core.customer (id) ON DELETE CASCADE\n"
        ")"
    )
    assert isinstance(statements, list)
    assert len(statements) >= 1
    assert statements[0] == expected