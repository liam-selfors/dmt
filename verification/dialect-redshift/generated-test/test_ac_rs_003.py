# hotdocs-criterion: sha256:59812374e1a137b440f5bc318fab603b2fd9d78c265821156ef137e2dae78a18
import copy
import importlib.util
import inspect
import os
import sys
from pathlib import Path

import pytest

import dialect_redshift


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def set_field(value, name, new):
    if isinstance(value, dict):
        value[name] = new
    else:
        setattr(value, name, new)


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def _gen_dir():
    return next(p for p in Path(dialect_redshift.__file__).resolve().parents if p.name == "gen")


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


def _unsupported_operation(dialect_obj):
    for cls in type(dialect_obj).__mro__:
        if cls.__name__ == "BaseDialect":
            module = sys.modules.get(cls.__module__) or inspect.getmodule(cls)
            return module.UnsupportedOperation
    return _load_dependency("dialect-core").UnsupportedOperation


def _column(name, type_text, nullable=True, identity=False):
    return {"name": name, "type": type_text, "nullable": nullable, "default": None,
            "identity": identity, "description": "", "classification": None, "tags": [],
            "accepted_values": None, "meta": {}, "renamed_from": None}


def _node(name, columns, primary_key=None, foreign_keys=None):
    return {"unique_id": "entity.shop." + name, "resource_type": "entity", "package": "shop",
            "name": name, "database": None, "schema": "core", "source_name": None,
            "description": "", "subject_area": None, "tags": [], "owner": None, "meta": {},
            "columns": columns, "primary_key": primary_key, "unique_keys": [],
            "foreign_keys": foreign_keys or [], "checks": [], "indexes": [], "physical": {},
            "grants": [], "renamed_from": None,
            "original_file_path": "models/" + name + ".yml"}


def _manifest():
    mt = _load_dependency("manifest-types")
    customer = _node("customer", [_column("id", "bigint")])
    orders = _node(
        "orders",
        [_column("id", "bigint", nullable=False, identity=True),
         _column("customer_id", "bigint"),
         _column("note", "string(20)")],
        primary_key={"name": "pk_orders", "columns": ["id"], "enforcement": "auto"},
        foreign_keys=[{"name": "fk_orders_customer", "columns": ["customer_id"],
                       "ref_unique_id": "entity.shop.customer", "referenced_columns": ["id"],
                       "on_delete": "cascade", "on_update": "no_action",
                       "cardinality": "many_to_one", "optional": False,
                       "enforcement": "auto"}],
    )
    d = {"metadata": {"dmt_schema_version": 1, "dmt_version": "0.1.0",
                      "generated_at": "2026-11-16T10:00:00Z", "invocation_id": "test"},
         "project_name": "shop", "target_name": "dev", "adapter_type": "redshift",
         "defaults": {"enforcement": "auto", "strict_constraints": False},
         "nodes": {"entity.shop.customer": customer, "entity.shop.orders": orders}}
    return mt.manifest_from_dict(d)


def _col(node, name):
    return next(c for c in field(node, "columns") if field(c, "name") == name)


def test_ac_rs_003_renderers():
    repo_root = str(_gen_dir().parent)
    manifest = _manifest()
    d = dialect_redshift.dialect(repo_root=repo_root)
    bound = d.bind(manifest)
    assert bound is d
    orders = field(manifest, "nodes")["entity.shop.orders"]
    modes = {"pk_orders": "informational", "fk_orders_customer": "informational"}

    stmts = d.create_table(orders, modes)
    assert stmts[0] == (
        "CREATE TABLE core.orders (\n"
        "  id BIGINT IDENTITY(1,1) NOT NULL,\n"
        "  customer_id BIGINT,\n"
        "  note VARCHAR(20),\n"
        "  CONSTRAINT pk_orders PRIMARY KEY (id),\n"
        "  CONSTRAINT fk_orders_customer FOREIGN KEY (customer_id) REFERENCES core.customer (id)\n"
        ")"
    )

    old_note = _col(orders, "note")
    new_note = copy.deepcopy(old_note)
    set_field(new_note, "type", "string(40)")
    assert d.alter_column_type(orders, new_note, old=old_note) == [
        "ALTER TABLE core.orders ALTER COLUMN note TYPE VARCHAR(40)"
    ]

    unsupported = _unsupported_operation(d)

    old_id = _col(orders, "id")
    new_id = copy.deepcopy(old_id)
    set_field(new_id, "type", "decimal(20,0)")
    with pytest.raises(unsupported):
        d.alter_column_type(orders, new_id, old=old_id)

    nullable_col = copy.deepcopy(_col(orders, "customer_id"))
    set_field(nullable_col, "nullable", False)
    with pytest.raises(unsupported):
        d.alter_column_nullable(orders, nullable_col)