# hotdocs-criterion: sha256:3c611e705776d8b76928d140a6a91f5757decd069e091a84ece52ce8d1b4fb3f
import importlib.util
import os
import sys
from pathlib import Path

import pytest

import dialect_oracle


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _gen_dir():
    return next(p for p in Path(dialect_oracle.__file__).resolve().parents if p.name == "gen")


def _load_dependency(slug):
    module_name = slug.replace("-", "_")
    base = _gen_dir() / slug
    path = base / (module_name + ".py")
    if not path.is_file():
        path = base / module_name / "__init__.py"
    existing = sys.modules.get(module_name)
    if existing is not None and getattr(existing, "__file__", None):
        try:
            if os.path.realpath(existing.__file__) == os.path.realpath(str(path)):
                return existing
        except Exception:
            pass
    return load_module(str(path), module_name)


def _column(name, type_text, nullable=True):
    return {
        "name": name, "type": type_text, "nullable": nullable, "default": None,
        "identity": False, "description": "", "classification": None, "tags": [],
        "accepted_values": None, "meta": {}, "renamed_from": None,
    }


def _node(name, columns, primary_key=None, foreign_keys=None):
    return {
        "unique_id": "entity.shop." + name, "resource_type": "entity", "package": "shop",
        "name": name, "database": None, "schema": "core", "source_name": None,
        "description": "", "subject_area": None, "tags": [], "owner": None, "meta": {},
        "columns": columns, "primary_key": primary_key, "unique_keys": [],
        "foreign_keys": foreign_keys or [], "checks": [], "indexes": [], "physical": {},
        "grants": [], "renamed_from": None,
        "original_file_path": "models/" + name + ".yml",
    }


def _fk(name, on_delete="no_action", on_update="no_action"):
    return {
        "name": name, "columns": ["customer_id"],
        "ref_unique_id": "entity.shop.customer", "referenced_columns": ["customer_id"],
        "on_delete": on_delete, "on_update": on_update,
        "cardinality": "many_to_one", "optional": False, "enforcement": "native",
    }


def _is_unsupported(exc):
    return any(cls.__name__ == "UnsupportedOperation" for cls in type(exc).__mro__)


def test_ac_ora_004_fk_actions():
    manifest_types = _load_dependency("manifest-types")

    fks = [
        _fk("fk_orders_c1", on_delete="set_null"),
        _fk("fk_orders_c2", on_delete="restrict"),
        _fk("fk_orders_c3", on_delete="set_default"),
        _fk("fk_orders_c4", on_update="cascade"),
    ]
    customer = _node(
        "customer",
        [_column("customer_id", "bigint", nullable=False)],
        primary_key={"name": "pk_customer", "columns": ["customer_id"], "enforcement": "native"},
    )
    orders = _node(
        "orders",
        [_column("order_id", "bigint", nullable=False), _column("customer_id", "bigint")],
        primary_key={"name": "pk_orders", "columns": ["order_id"], "enforcement": "native"},
        foreign_keys=fks,
    )
    manifest_dict = {
        "metadata": {"dmt_schema_version": 1, "dmt_version": "0.1.0",
                     "generated_at": "2026-11-16T10:00:00Z", "invocation_id": "test"},
        "project_name": "shop", "target_name": "dev", "adapter_type": "oracle",
        "defaults": {"enforcement": "auto", "strict_constraints": False},
        "nodes": {"entity.shop.customer": customer, "entity.shop.orders": orders},
    }
    manifest = manifest_types.manifest_from_dict(manifest_dict)

    d = dialect_oracle.dialect()
    bound = d.bind(manifest)
    if bound is not None:
        d = bound

    orders_node = field(manifest, "nodes")["entity.shop.orders"]
    node_fks = list(field(orders_node, "foreign_keys"))
    by_name = {field(k, "name"): k for k in node_fks}

    first = d.constraint_body("foreign_key", by_name["fk_orders_c1"], "native")
    assert first.rstrip().endswith("ON DELETE SET NULL"), first

    second = d.constraint_body("foreign_key", by_name["fk_orders_c2"], "native")
    assert "REFERENCES" in second
    assert " ON DELETE" not in second and " ON UPDATE" not in second, second
    assert " ON " not in second, second

    for name in ("fk_orders_c3", "fk_orders_c4"):
        with pytest.raises(Exception) as info:
            d.constraint_body("foreign_key", by_name[name], "native")
        assert _is_unsupported(info.value), repr(info.value)