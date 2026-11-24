# hotdocs-criterion: sha256:66266027903dd1b9edf181fe8e266c7d3522330647928c8675b7804cfd2b7625
import importlib.util
import os
import sys
from pathlib import Path

import pytest

import dialect_redshift


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def _gen_dir():
    return next(p for p in Path(dialect_redshift.__file__).resolve().parents if p.name == "gen")


def _dep_path(slug):
    module_name = slug.replace("-", "_")
    base = _gen_dir() / slug
    flat = base / (module_name + ".py")
    if flat.is_file():
        return flat, module_name
    return base / module_name / "__init__.py", module_name


def _get_dep(slug):
    path, module_name = _dep_path(slug)
    existing = sys.modules.get(module_name)
    if existing is not None and getattr(existing, "__file__", None):
        try:
            if os.path.realpath(existing.__file__) == os.path.realpath(str(path)):
                return existing
        except Exception:
            pass
    return load_module(str(path), module_name)


def _is_unsupported(exc):
    return any(cls.__name__ == "UnsupportedOperation" for cls in type(exc).__mro__)


def _column(name, type_text, nullable=True, identity=False):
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


def _manifest_dict():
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
    return {
        "metadata": {
            "dmt_schema_version": 1,
            "dmt_version": "0.1.0",
            "generated_at": "2026-11-16T10:00:00Z",
            "invocation_id": "00000000-0000-0000-0000-000000000000",
        },
        "project_name": "shop",
        "target_name": "dev",
        "adapter_type": "redshift",
        "defaults": {"enforcement": "auto", "strict_constraints": False},
        "nodes": {
            "entity.shop.customer": customer,
            "entity.shop.orders": orders,
        },
    }


def _find_column(node, name):
    for c in field(node, "columns"):
        if field(c, "name") == name:
            return c
    raise AssertionError("column not found: " + name)


def test_ac_rs_003_renderers():
    d = dialect_redshift.dialect()
    manifest_types = _get_dep("manifest-types")
    manifest = manifest_types.manifest_from_dict(_manifest_dict())
    d.bind(manifest)

    nodes = field(manifest, "nodes")
    orders = nodes["entity.shop.orders"]

    modes = {"pk_orders": "informational", "fk_orders_customer": "informational"}
    statements = d.create_table(orders, modes)
    assert statements[0] == (
        "CREATE TABLE core.orders (\n"
        "  id BIGINT IDENTITY(1,1) NOT NULL,\n"
        "  customer_id BIGINT,\n"
        "  note VARCHAR(20),\n"
        "  CONSTRAINT pk_orders PRIMARY KEY (id),\n"
        "  CONSTRAINT fk_orders_customer FOREIGN KEY (customer_id) REFERENCES core.customer (id)\n"
        ")"
    )

    Column = type(_find_column(orders, "note"))

    def make_col(name, type_text, nullable=True, identity=False):
        data = _column(name, type_text, nullable=nullable, identity=identity)
        if isinstance(_find_column(orders, "note"), dict):
            return data
        return Column(**data)

    old_note = make_col("note", "string(20)")
    new_note = make_col("note", "string(40)")
    assert d.alter_column_type(orders, new_note, old=old_note) == [
        "ALTER TABLE core.orders ALTER COLUMN note TYPE VARCHAR(40)"
    ]

    old_id = make_col("id", "bigint", nullable=False, identity=True)
    new_id = make_col("id", "decimal(20,0)", nullable=False, identity=True)
    with pytest.raises(Exception) as info:
        d.alter_column_type(orders, new_id, old=old_id)
    assert _is_unsupported(info.value)

    nullable_note = make_col("note", "string(20)", nullable=False)
    with pytest.raises(Exception) as info2:
        d.alter_column_nullable(orders, nullable_note)
    assert _is_unsupported(info2.value)