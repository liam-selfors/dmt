# hotdocs-criterion: sha256:b3dcbfbc3efff7f901d76c9112e28698d7421a77a7181736f7f341ad9796538a
"""AC-DCORE-023: BaseDialect.fold_identifier and with_stored_names (R-DCORE-015)."""

import importlib.util
import os
import sys
from pathlib import Path

import dialect_core


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def _gen_dir():
    for p in Path(dialect_core.__file__).resolve().parents:
        if p.name == "gen":
            return p
    return Path.cwd() / "gen"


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


def _column(name, type_text, nullable):
    return {
        "name": name,
        "type": type_text,
        "nullable": nullable,
        "default": None,
        "identity": False,
        "description": "",
        "classification": None,
        "tags": [],
        "accepted_values": None,
        "meta": {},
        "renamed_from": None,
    }


def _node(unique_id, name, schema, columns, primary_key, foreign_keys):
    return {
        "unique_id": unique_id,
        "resource_type": "entity",
        "package": "shop",
        "name": name,
        "database": None,
        "schema": schema,
        "source_name": None,
        "description": "",
        "subject_area": None,
        "tags": [],
        "owner": None,
        "meta": {},
        "columns": columns,
        "primary_key": primary_key,
        "unique_keys": [],
        "foreign_keys": foreign_keys,
        "checks": [],
        "indexes": [],
        "physical": {},
        "grants": [],
        "renamed_from": None,
        "original_file_path": "models/shop.yml",
    }


def _build_manifest():
    mt = _manifest_types()
    customer = _node(
        "entity.shop.Customer",
        "Customer",
        "shop",
        [_column("customer_id", "bigint", False)],
        {"name": "pk_customer", "columns": ["customer_id"], "enforcement": "auto"},
        [],
    )
    orders = _node(
        "entity.shop.orders",
        "orders",
        "shop",
        [_column("order_id", "bigint", False), _column("customer_id", "bigint", False)],
        {"name": "pk_orders", "columns": ["order_id"], "enforcement": "auto"},
        [
            {
                "name": "fk_orders_customer",
                "columns": ["customer_id"],
                "ref_unique_id": "entity.shop.Customer",
                "referenced_columns": ["customer_id"],
                "on_delete": "no_action",
                "on_update": "no_action",
                "cardinality": "many_to_one",
                "optional": False,
                "enforcement": "auto",
            }
        ],
    )
    data = {
        "metadata": mt.new_metadata(),
        "project_name": "shop",
        "target_name": "dev",
        "adapter_type": "duckdb",
        "defaults": {"enforcement": "auto", "strict_constraints": False},
        "nodes": {
            "entity.shop.Customer": customer,
            "entity.shop.orders": orders,
        },
    }
    return mt.manifest_from_dict(data)


def test_ac_dcore_023_with_stored_names_quotes_exact_stored_names():
    m = _build_manifest()
    nodes = field(m, "nodes")
    customer = nodes["entity.shop.Customer"]
    orders = nodes["entity.shop.orders"]
    fk = field(orders, "foreign_keys")[0]

    d = dialect_core.BaseDialect()
    d.bind(m)
    q = d.with_stored_names({"Customer", "Email"})

    # Base fold leaves the name unchanged.
    assert d.fold_identifier("Customer") == "Customer"

    # Same class.
    assert type(q) is dialect_core.BaseDialect

    # q quotes exactly the stored names; everything else as the original renders it.
    assert q.quote_identifier("Customer") == '"Customer"'
    assert q.quote_identifier("customer") == "customer"
    assert q.quote_identifier("select") == '"select"'

    # The original is unchanged.
    assert d.quote_identifier("Customer") == "Customer"

    # Relation of a node with schema shop and name Customer.
    assert q.relation(customer) == 'shop."Customer"'

    # q's bound manifest is m: a foreign key resolves its target through it.
    body = q.constraint_body("foreign_key", fk)
    assert body == 'FOREIGN KEY (customer_id) REFERENCES shop."Customer" (customer_id)'