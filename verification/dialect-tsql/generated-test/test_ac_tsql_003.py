# hotdocs-criterion: sha256:03a32fa25f52ad1a4839e316d542624ab1b0d69a8b702700be9e37a3fb29fb0d
"""AC-TSQL-003: T-SQL create_table renders identity, named defaults, explicit
NULL/NOT NULL, a native primary key and a native foreign key with ON DELETE."""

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


def _gen_dir():
    return next(p for p in Path(dialect_tsql.__file__).resolve().parents if p.name == "gen")


def _load_dependency(slug):
    module_name = slug.replace("-", "_")
    base = _gen_dir() / slug
    flat = base / (module_name + ".py")
    path = flat if flat.is_file() else base / module_name / "__init__.py"
    existing = sys.modules.get(module_name)
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file and Path(existing_file).resolve() == path.resolve():
            return existing
    return load_module(str(path), module_name)


class _Modes(dict):
    """A name -> mode mapping that also exposes ResolvedEnforcement fields."""

    def __init__(self, modes, kinds):
        super().__init__(modes)
        self.modes = dict(modes)
        self.kinds = dict(kinds)
        self.errors = []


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


def test_ac_tsql_003_create_table_native():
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
        "metadata": mt.new_metadata(),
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

    modes = _Modes(
        {"pk_orders": "native", "fk_orders_customer": "native"},
        {"pk_orders": "primary_key", "fk_orders_customer": "foreign_key"},
    )

    statements = d.create_table(orders_node, modes)

    assert isinstance(statements, list)
    assert len(statements) >= 1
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
    assert statements[0] == expected