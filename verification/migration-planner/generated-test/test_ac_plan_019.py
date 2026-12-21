# hotdocs-criterion: sha256:abf09edd1aa9f0991fba5c3aa0bbd3fe6731e2a829bc143744bfad0a03931df1
import dataclasses
import importlib.util
import os
import sys
from pathlib import Path

import pytest

import migration_planner


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _candidate_gen_dirs():
    seen = []
    starts = []
    mp_file = getattr(migration_planner, "__file__", None)
    if mp_file:
        starts.append(Path(mp_file).resolve())
    starts.append(Path(__file__).resolve())
    starts.append(Path(os.getcwd()).resolve() / "_")
    for start in starts:
        for p in start.parents:
            if p.name == "gen" and p not in seen:
                seen.append(p)
            g = p / "gen"
            if g.is_dir() and g not in seen:
                seen.append(g)
    return seen


def _dep_path(slug):
    module_name = slug.replace("-", "_")
    for gen in _candidate_gen_dirs():
        base = gen / slug
        flat = base / (module_name + ".py")
        if flat.is_file():
            return flat
        pkg = base / module_name / "__init__.py"
        if pkg.is_file():
            return pkg
    raise RuntimeError("cannot locate dependency " + repr(slug))


def _load_dep(slug):
    module_name = slug.replace("-", "_")
    path = _dep_path(slug)
    existing = sys.modules.get(module_name)
    if existing is not None and getattr(existing, "__file__", None):
        try:
            if Path(existing.__file__).resolve() == path.resolve():
                return existing
        except OSError:
            pass
    return load_module(str(path), module_name)


_DEPS = {}


def _deps():
    if not _DEPS:
        _DEPS["dialect_core"] = _load_dep("dialect-core")
        _DEPS["manifest_types"] = _load_dep("manifest-types")
    return _DEPS["dialect_core"], _DEPS["manifest_types"]


def _with_not_valid(caps):
    if isinstance(caps, dict):
        out = dict(caps)
        out["not_valid"] = True
        return out
    if dataclasses.is_dataclass(caps):
        return dataclasses.replace(caps, not_valid=True)
    import copy
    out = copy.copy(caps)
    setattr(out, "not_valid", True)
    return out


def _make_nv_class(dialect_core):
    base_cls = dialect_core.BaseDialect

    class Nv(base_cls):
        """BaseDialect whose capabilities declare not_valid true."""

        @property
        def capabilities(self):
            if "_nv_base_caps" in self.__dict__:
                base = self.__dict__["_nv_base_caps"]
            else:
                base = super(Nv, self).capabilities
            return _with_not_valid(base)

        @capabilities.setter
        def capabilities(self, value):
            self.__dict__["_nv_base_caps"] = value

    return Nv


METADATA = {
    "dmt_schema_version": 1,
    "dmt_version": "0.0.0",
    "generated_at": "2026-11-16T10:00:00Z",
    "invocation_id": "test-invocation",
}


def _column(name, type_, nullable, physical=None):
    meta = {}
    if physical is not None:
        meta["physical_type"] = physical
    return {
        "name": name, "type": type_, "nullable": nullable, "default": None,
        "identity": False, "description": "", "classification": None, "tags": [],
        "accepted_values": None, "meta": meta, "renamed_from": None,
    }


def _node(unique_id, resource_type, package, name, columns, primary_key,
          unique_keys=None, foreign_keys=None, checks=None, meta=None, path=None):
    return {
        "unique_id": unique_id, "resource_type": resource_type, "package": package,
        "name": name, "database": None, "schema": "core", "source_name": None,
        "description": "", "subject_area": None, "tags": [], "owner": None,
        "meta": meta or {}, "columns": columns, "primary_key": primary_key,
        "unique_keys": unique_keys or [], "foreign_keys": foreign_keys or [],
        "checks": checks or [], "indexes": [], "physical": {}, "grants": [],
        "renamed_from": None, "original_file_path": path,
    }


def _fk(ref_unique_id):
    return {
        "name": "fk_orders_customer", "columns": ["customer_id"],
        "ref_unique_id": ref_unique_id, "referenced_columns": ["customer_id"],
        "on_delete": "no_action", "on_update": "no_action",
        "cardinality": "many_to_one", "optional": False, "enforcement": "auto",
    }


def _check():
    return {"name": "ck_orders_1", "expression": "amount >= 0", "enforcement": "auto"}


def _manifest(manifest_types, constraint_validation):
    customer = _node(
        "entity.shop.customer", "entity", "shop", "customer",
        [_column("customer_id", "bigint", False)],
        {"name": "pk_customer", "columns": ["customer_id"], "enforcement": "auto"},
        path="models/customer.yml",
    )
    orders = _node(
        "entity.shop.orders", "entity", "shop", "orders",
        [
            _column("order_id", "bigint", False),
            _column("customer_id", "bigint", False),
            _column("amount", "decimal(10,2)", False),
        ],
        {"name": "pk_orders", "columns": ["order_id"], "enforcement": "auto"},
        unique_keys=[{"name": "uq_orders_amount", "columns": ["amount"], "enforcement": "auto"}],
        foreign_keys=[_fk("entity.shop.customer")],
        checks=[_check()],
        path="models/orders.yml",
    )
    return manifest_types.manifest_from_dict({
        "metadata": dict(METADATA),
        "project_name": "shop", "target_name": "dev", "adapter_type": "duckdb",
        "defaults": {"enforcement": "auto", "strict_constraints": False,
                     "constraint_validation": constraint_validation},
        "nodes": {"entity.shop.customer": customer, "entity.shop.orders": orders},
    })


def _catalog(manifest_types, with_fk_and_check):
    customer = _node(
        "table.core.customer", "table", None, "customer",
        [_column("customer_id", "bigint", False, "BIGINT")],
        {"name": "pk_customer", "columns": ["customer_id"], "enforcement": "auto"},
    )
    foreign_keys = None
    checks = None
    meta = None
    if with_fk_and_check:
        foreign_keys = [_fk("table.core.customer")]
        checks = [_check()]
        meta = {"unvalidated_constraints": ["fk_orders_customer"]}
    orders = _node(
        "table.core.orders", "table", None, "orders",
        [
            _column("order_id", "bigint", False, "BIGINT"),
            _column("customer_id", "bigint", False, "BIGINT"),
            _column("amount", "decimal(10,2)", False, "DECIMAL(10,2)"),
        ],
        {"name": "pk_orders", "columns": ["order_id"], "enforcement": "auto"},
        foreign_keys=foreign_keys, checks=checks, meta=meta,
    )
    return manifest_types.manifest_from_dict({
        "metadata": dict(METADATA),
        "project_name": None, "target_name": "dev", "adapter_type": "duckdb",
        "defaults": {"enforcement": "auto", "strict_constraints": False},
        "nodes": {"table.core.customer": customer, "table.core.orders": orders},
    })


def test_deferred_on_base_dialect_warns_once_and_renders_as_usual():
    dialect_core, manifest_types = _deps()
    p = migration_planner.plan(
        _manifest(manifest_types, "deferred"),
        _catalog(manifest_types, False),
        dialect_core.BaseDialect(),
    )
    steps = list(field(p, "steps"))
    assert steps, "expected the missing constraints to be added"
    for s in steps:
        assert "NOT VALID" not in field(s, "sql")
        assert field(s, "phase") != "validate"
    expected = ("constraint_validation: deferred is not supported on ansi; "
                "constraints are checked when they are added")
    assert list(field(p, "warnings")).count(expected) == 1


def test_immediate_validates_unvalidated_catalog_constraint():
    dialect_core, manifest_types = _deps()
    Nv = _make_nv_class(dialect_core)
    p = migration_planner.plan(
        _manifest(manifest_types, "immediate"),
        _catalog(manifest_types, True),
        Nv(),
    )
    steps = list(field(p, "steps"))
    assert len(steps) == 2, [field(s, "sql") for s in steps]
    first, second = steps
    assert field(first, "kind") == "add_constraint"
    assert "uq_orders_amount" in field(first, "sql")
    assert field(second, "phase") == "validate"
    assert field(second, "kind") == "validate_constraint"
    assert field(second, "sql") == "ALTER TABLE core.orders VALIDATE CONSTRAINT fk_orders_customer"