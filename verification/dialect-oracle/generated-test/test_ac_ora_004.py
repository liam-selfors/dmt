# hotdocs-criterion: sha256:ef1ecc95d3b5e17d0f588342c733edda40128f1735d82dbf0ec70edad4e424bb
import importlib.util
import os
import sys
from pathlib import Path

import pytest

import dialect_oracle


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def _gen_dir():
    return next(p for p in Path(dialect_oracle.__file__).resolve().parents if p.name == "gen")


def _dep_path(slug):
    module_name = slug.replace("-", "_")
    base = _gen_dir() / slug
    flat = base / (module_name + ".py")
    if flat.is_file():
        return flat, module_name
    return base / module_name / "__init__.py", module_name


def _load_dep(slug):
    path, module_name = _dep_path(slug)
    existing = sys.modules.get(module_name)
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file and os.path.realpath(existing_file) == os.path.realpath(str(path)):
            return existing
    return load_module(str(path), module_name)


def _column(name, type_, nullable=True):
    return {
        "name": name,
        "type": type_,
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


def _fk(name, on_delete="no_action", on_update="no_action"):
    return {
        "name": name,
        "columns": ["customer_id"],
        "ref_unique_id": "entity.shop.customer",
        "referenced_columns": ["customer_id"],
        "on_delete": on_delete,
        "on_update": on_update,
        "cardinality": "many_to_one",
        "optional": True,
        "enforcement": "native",
    }


def _node(name, columns, primary_key, foreign_keys):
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
        "foreign_keys": foreign_keys,
        "checks": [],
        "indexes": [],
        "physical": {},
        "grants": [],
        "renamed_from": None,
        "original_file_path": "models/" + name + ".yml",
    }


def _manifest_dict():
    customer = _node(
        "customer",
        [_column("customer_id", "bigint", nullable=False)],
        {"name": "pk_customer", "columns": ["customer_id"], "enforcement": "native"},
        [],
    )
    orders = _node(
        "orders",
        [
            _column("order_id", "bigint", nullable=False),
            _column("customer_id", "bigint", nullable=True),
        ],
        {"name": "pk_orders", "columns": ["order_id"], "enforcement": "native"},
        [
            _fk("fk_orders_customer_setnull", on_delete="set_null"),
            _fk("fk_orders_customer_restrict", on_delete="restrict"),
            _fk("fk_orders_customer_setdefault", on_delete="set_default"),
            _fk("fk_orders_customer_updcascade", on_update="cascade"),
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
        "adapter_type": "oracle",
        "defaults": {"enforcement": "auto", "strict_constraints": False},
        "nodes": {
            "entity.shop.customer": customer,
            "entity.shop.orders": orders,
        },
    }


def _is_unsupported(exc):
    return any(cls.__name__ == "UnsupportedOperation" for cls in type(exc).__mro__)


def _single_statement(result):
    if isinstance(result, (list, tuple)):
        assert len(result) == 1, result
        return result[0]
    return result


def test_ac_ora_004_fk_actions_native_mode():
    manifest_types = _load_dep("manifest-types")
    manifest = manifest_types.manifest_from_dict(_manifest_dict())

    d = dialect_oracle.dialect()
    bound = d.bind(manifest)
    if bound is not None:
        d = bound

    orders = field(manifest, "nodes")["entity.shop.orders"]
    fks = {field(fk, "name"): fk for fk in field(orders, "foreign_keys")}

    first = _single_statement(
        d.constraint_body("foreign_key", fks["fk_orders_customer_setnull"], mode="native")
    )
    assert isinstance(first, str)
    assert first.rstrip().endswith("ON DELETE SET NULL"), first

    second = _single_statement(
        d.constraint_body("foreign_key", fks["fk_orders_customer_restrict"], mode="native")
    )
    assert isinstance(second, str)
    upper = second.upper()
    assert "ON DELETE" not in upper, second
    assert "ON UPDATE" not in upper, second
    assert "RESTRICT" not in upper, second
    assert "REFERENCES" in upper, second

    with pytest.raises(Exception) as excinfo:
        d.constraint_body("foreign_key", fks["fk_orders_customer_setdefault"], mode="native")
    assert _is_unsupported(excinfo.value), repr(excinfo.value)

    with pytest.raises(Exception) as excinfo:
        d.constraint_body("foreign_key", fks["fk_orders_customer_updcascade"], mode="native")
    assert _is_unsupported(excinfo.value), repr(excinfo.value)