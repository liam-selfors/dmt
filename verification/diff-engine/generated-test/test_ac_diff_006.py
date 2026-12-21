# hotdocs-criterion: sha256:5ccde6e269b7897065678dbc12eaeb670caf042761f1d40310e3e554afbfe4fd
import importlib.util
import os
import sys
from pathlib import Path

import diff_engine


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _gen_dir():
    return next(p for p in Path(diff_engine.__file__).resolve().parents if p.name == "gen")


def _dep(slug):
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


def _metadata():
    return {
        "dmt_schema_version": 1,
        "dmt_version": "0.1.0a1",
        "generated_at": "2026-11-16T10:00:00Z",
        "invocation_id": "test",
    }


def _column(name, type_text="bigint", nullable=True, physical=None):
    meta = {}
    if physical is not None:
        meta = {"physical_type": physical}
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
        "meta": meta,
        "renamed_from": None,
    }


def _node(unique_id, resource_type, package, name, columns, primary_key=None,
          unique_keys=None, foreign_keys=None, original_file_path=None):
    return {
        "unique_id": unique_id,
        "resource_type": resource_type,
        "package": package,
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
        "unique_keys": unique_keys or [],
        "foreign_keys": foreign_keys or [],
        "checks": [],
        "indexes": [],
        "physical": {},
        "grants": [],
        "renamed_from": None,
        "original_file_path": original_file_path,
    }


def _fk(name, columns, ref_unique_id, referenced_columns, enforcement):
    return {
        "name": name,
        "columns": columns,
        "ref_unique_id": ref_unique_id,
        "referenced_columns": referenced_columns,
        "on_delete": "no_action",
        "on_update": "no_action",
        "cardinality": "many_to_one",
        "optional": False,
        "enforcement": enforcement,
    }


def _desired(mt):
    orders = _node(
        "entity.shop.orders", "entity", "shop", "orders",
        [_column("id", nullable=False), _column("ref", "string"), _column("customer_id")],
        primary_key={"name": "pk_orders", "columns": ["id"], "enforcement": "native"},
        unique_keys=[{"name": "uq_orders_ref", "columns": ["ref"], "enforcement": "informational"}],
        foreign_keys=[_fk("fk_orders_customer", ["customer_id"], "entity.shop.customer", ["id"], "native")],
        original_file_path="models/orders.yml",
    )
    customer = _node(
        "entity.shop.customer", "entity", "shop", "customer",
        [_column("id", nullable=False)],
        original_file_path="models/customer.yml",
    )
    return mt.manifest_from_dict({
        "metadata": _metadata(),
        "project_name": "shop",
        "target_name": "dev",
        "adapter_type": "postgres",
        "defaults": {"enforcement": "auto", "strict_constraints": False},
        "nodes": {"entity.shop.orders": orders, "entity.shop.customer": customer},
    })


def _catalog(mt, fk_ref_table):
    orders = _node(
        "table.core.orders", "table", None, "orders",
        [
            _column("ID", "bigint", False, "BIGINT"),
            _column("ref", "string", True, "VARCHAR"),
            _column("customer_id", "bigint", True, "BIGINT"),
        ],
        primary_key={"name": "orders_id_pkey", "columns": ["ID"], "enforcement": "auto"},
        unique_keys=[{"name": "orders_ref_key", "columns": ["ref"], "enforcement": "auto"}],
        foreign_keys=[_fk("x_fk", ["customer_id"], "table.core." + fk_ref_table, ["id"], "auto")],
    )
    customer = _node(
        "table.core.customer", "table", None, "customer",
        [_column("id", "bigint", False, "BIGINT")],
    )
    nodes = {"table.core.orders": orders, "table.core.customer": customer}
    if fk_ref_table != "customer":
        nodes["table.core." + fk_ref_table] = _node(
            "table.core." + fk_ref_table, "table", None, fk_ref_table,
            [_column("id", "bigint", False, "BIGINT")],
        )
    return mt.manifest_from_dict({
        "metadata": _metadata(),
        "project_name": None,
        "target_name": "dev",
        "adapter_type": "postgres",
        "defaults": {"enforcement": "auto", "strict_constraints": False},
        "nodes": nodes,
    })


MODES = {
    "entity.shop.orders": {
        "pk_orders": "native",
        "uq_orders_ref": "informational",
        "fk_orders_customer": "native",
    },
    "entity.shop.customer": {},
}

CONSTRAINT_KINDS = ("add_constraint", "drop_constraint", "validate_constraint")


def _constraint_changes(changeset):
    return [c for c in field(changeset, "changes") if field(c, "kind") in CONSTRAINT_KINDS]


def test_ac_diff_006_structural_constraint_matching():
    mt = _dep("manifest-types")
    dc = _dep("dialect-core")
    dialect = dc.BaseDialect()

    result = diff_engine.diff(_desired(mt), _catalog(mt, "customer"), dialect, MODES)
    changes = _constraint_changes(result)
    assert changes == [], "expected no constraint changes, got " + repr(changes)

    dialect2 = dc.BaseDialect()
    result2 = diff_engine.diff(_desired(mt), _catalog(mt, "client"), dialect2, MODES)
    changes2 = _constraint_changes(result2)

    adds = [
        c for c in changes2
        if field(c, "kind") == "add_constraint"
        and field(c, "constraint") == "fk_orders_customer"
    ]
    assert len(adds) == 1, repr(changes2)
    assert field(adds[0], "detail")["mode"] == "native"
    assert field(adds[0], "unique_id") == "entity.shop.orders"

    drops = [
        c for c in changes2
        if field(c, "kind") == "drop_constraint"
        and field(c, "detail").get("name") == "x_fk"
    ]
    assert len(drops) == 1, repr(changes2)

    # The primary and unique keys still match structurally.
    for c in changes2:
        assert field(c, "constraint") not in ("pk_orders", "uq_orders_ref"), repr(c)
        if field(c, "kind") == "drop_constraint":
            assert field(c, "detail").get("name") not in ("orders_id_pkey", "orders_ref_key"), repr(c)