# hotdocs-criterion: sha256:bc298a428e356ffacf1385183d80ba94931dba9b3cbfeab8af3d485a6a85be17
"""AC-TSQL-005: fabric create_table renders no inline constraints and follows
CREATE TABLE with one add_constraint statement per declared constraint, in
primary key, unique keys, foreign keys order."""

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


def _load_manifest_types():
    gen = next(
        p for p in Path(dialect_tsql.__file__).resolve().parents if p.name == "gen"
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


def _node(unique_id, name, columns, primary_key, unique_keys, foreign_keys):
    return {
        "unique_id": unique_id,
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
        "unique_keys": unique_keys,
        "foreign_keys": foreign_keys,
        "checks": [],
        "indexes": [],
        "physical": {},
        "grants": [],
        "renamed_from": None,
        "original_file_path": "models/" + name + ".yml",
    }


def _build_manifest(mt):
    customer = _node(
        "entity.shop.customer",
        "customer",
        [_column("id", "bigint", False)],
        {"name": "pk_customer", "columns": ["id"], "enforcement": "auto"},
        [],
        [],
    )
    orders = _node(
        "entity.shop.orders",
        "orders",
        [_column("id", "bigint", False), _column("customer_id", "bigint", True)],
        {"name": "pk_orders", "columns": ["id"], "enforcement": "auto"},
        [
            {
                "name": "uq_orders_customer_id",
                "columns": ["customer_id"],
                "enforcement": "auto",
            }
        ],
        [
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
    )
    data = {
        "metadata": {
            "dmt_schema_version": 1,
            "dmt_version": "0.1.0a1",
            "generated_at": "2026-11-16T10:00:00Z",
            "invocation_id": "00000000-0000-0000-0000-000000000000",
        },
        "project_name": "shop",
        "target_name": "dev",
        "adapter_type": "fabric",
        "defaults": {"enforcement": "auto", "strict_constraints": False},
        "nodes": {
            "entity.shop.customer": customer,
            "entity.shop.orders": orders,
        },
    }
    return mt.manifest_from_dict(data)


def test_ac_tsql_005_fabric_create_table_constraints_as_alter_statements():
    mt = _load_manifest_types()
    manifest = _build_manifest(mt)
    nodes = field(manifest, "nodes")
    orders = nodes["entity.shop.orders"]

    d = dialect_tsql.dialect("fabric")
    bound = d.bind(manifest)
    if bound is not None:
        d = bound

    modes = {
        "pk_orders": "informational",
        "uq_orders_customer_id": "informational",
        "fk_orders_customer": "informational",
    }

    statements = d.create_table(orders, modes)
    statements = list(statements)
    assert len(statements) >= 4, statements

    create = statements[0]
    lines = create.split("\n")
    assert lines[0] == "CREATE TABLE core.orders (", create
    assert lines[-1].startswith(")"), create
    items = [line.rstrip(",") for line in lines[1:-1]]
    assert len(items) == 2, create
    assert items[0].startswith("  id "), create
    assert items[1].startswith("  customer_id "), create
    for item in items:
        assert "CONSTRAINT" not in item.upper(), create
        assert "PRIMARY KEY" not in item.upper(), create
        assert "UNIQUE" not in item.upper(), create
        assert "FOREIGN KEY" not in item.upper(), create
        assert "REFERENCES" not in item.upper(), create
    assert "PRIMARY KEY" not in create
    assert "FOREIGN KEY" not in create

    expected = [
        "ALTER TABLE core.orders ADD CONSTRAINT pk_orders PRIMARY KEY NONCLUSTERED (id) NOT ENFORCED",
        "ALTER TABLE core.orders ADD CONSTRAINT uq_orders_customer_id UNIQUE NONCLUSTERED (customer_id) NOT ENFORCED",
        "ALTER TABLE core.orders ADD CONSTRAINT fk_orders_customer FOREIGN KEY (customer_id) REFERENCES core.customer (id) NOT ENFORCED",
    ]
    assert statements[1:4] == expected, statements

    add_constraint_statements = [s for s in statements if "ADD CONSTRAINT" in s]
    assert add_constraint_statements == expected, statements