# hotdocs-criterion: sha256:d1ec997c2d4be7bade17163cd1cc3c66d153c38b38fde34b01f305e8a83fc6f5
import importlib.util
import os
import sys
from pathlib import Path

import pytest

import dialect_redshift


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
        try:
            if os.path.realpath(existing.__file__) == os.path.realpath(str(path)):
                return existing
        except Exception:
            pass
    return load_module(str(path), module_name)


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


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


def _node(name, columns, *, primary_key=None, foreign_keys=None):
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


def _build_manifest(mt):
    customer = _node("customer", [_column("id", "bigint")])
    orders = _node(
        "orders",
        [
            _column("id", "bigint", nullable=False, identity=True),
            _column("customer_id", "bigint"),
            _column("note", "string(20)"),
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
    d = {
        "metadata": mt.new_metadata(),
        "project_name": "shop",
        "target_name": "dev",
        "adapter_type": "redshift",
        "defaults": {"enforcement": "auto", "strict_constraints": False},
        "nodes": {
            "entity.shop.customer": customer,
            "entity.shop.orders": orders,
        },
    }
    return mt.manifest_from_dict(d)


def _is_unsupported(exc):
    return any(cls.__name__ == "UnsupportedOperation" for cls in type(exc).__mro__)


def _find_column(node, name):
    for c in field(node, "columns"):
        if field(c, "name") == name:
            return c
    raise AssertionError("column not found: " + name)


def test_ac_rs_003_renderers_override_base():
    mt = _load_dependency("manifest-types")
    manifest = _build_manifest(mt)
    d = dialect_redshift.dialect().bind(manifest)

    orders = field(manifest, "nodes")["entity.shop.orders"]
    modes = {"pk_orders": "informational", "fk_orders_customer": "informational"}

    stmts = d.create_table(orders, modes)
    expected_create = (
        "CREATE TABLE core.orders (\n"
        "  id BIGINT IDENTITY(1,1) NOT NULL,\n"
        "  customer_id BIGINT,\n"
        "  note VARCHAR(20),\n"
        "  CONSTRAINT pk_orders PRIMARY KEY (id),\n"
        "  CONSTRAINT fk_orders_customer FOREIGN KEY (customer_id) REFERENCES core.customer (id)\n"
        ")"
    )
    assert stmts[0] == expected_create

    Column = mt.Column
    old_note = _find_column(orders, "note")
    new_note = Column(**dict(_column("note", "string(40)")))
    assert d.alter_column_type(orders, new_note, old=old_note) == [
        "ALTER TABLE core.orders ALTER COLUMN note TYPE VARCHAR(40)"
    ]

    old_id = _find_column(orders, "id")
    new_id = Column(**dict(_column("id", "decimal(20,0)", nullable=False, identity=True)))
    with pytest.raises(ValueError) as info:
        d.alter_column_type(orders, new_id, old=old_id)
    assert _is_unsupported(info.value)

    nullable_col = Column(**dict(_column("note", "string(20)", nullable=False)))
    with pytest.raises(ValueError) as info2:
        d.alter_column_nullable(orders, nullable_col)
    assert _is_unsupported(info2.value)