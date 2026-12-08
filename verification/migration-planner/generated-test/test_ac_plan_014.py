# hotdocs-criterion: sha256:daaa907908af9aebc69c09603638afd495fe87d415cf78afc3c880910aebe5b8
"""AC-PLAN-014: a rebuild that itself fails raises PlanError, never UnsupportedOperation."""

import dataclasses
import importlib.util
import os
import sys
from pathlib import Path

import pytest

import migration_planner


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def _gen_dir():
    return next(p for p in Path(migration_planner.__file__).resolve().parents if p.name == "gen")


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


def _column(name, type_text, physical=None):
    meta = {}
    if physical is not None:
        meta = {"physical_type": physical}
    return {
        "name": name,
        "type": type_text,
        "nullable": True,
        "default": None,
        "identity": False,
        "description": "",
        "classification": None,
        "tags": [],
        "accepted_values": None,
        "meta": meta,
        "renamed_from": None,
    }


def _fk(name, columns, ref_unique_id, referenced_columns):
    return {
        "name": name,
        "columns": list(columns),
        "ref_unique_id": ref_unique_id,
        "referenced_columns": list(referenced_columns),
        "on_delete": "no_action",
        "on_update": "no_action",
        "cardinality": "many_to_one",
        "optional": False,
        "enforcement": "auto",
    }


def _node(unique_id, resource_type, package, name, columns, foreign_keys, file_path):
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
        "primary_key": None,
        "unique_keys": [],
        "foreign_keys": foreign_keys,
        "checks": [],
        "indexes": [],
        "physical": {},
        "grants": [],
        "renamed_from": None,
        "original_file_path": file_path,
    }


def test_ac_plan_014_failed_rebuild_raises_plan_error():
    manifest_types = _load_dependency("manifest-types")
    dialect_core = _load_dependency("dialect-core")

    UnsupportedOperation = dialect_core.UnsupportedOperation

    class LakeDialect(dialect_core.BaseDialect):
        name = "lake"

        def __init__(self, *, quoting=False):
            super().__init__(quoting=quoting)
            self.name = "lake"
            self.variant = None
            self.capabilities = dataclasses.replace(
                self.capabilities, dialect="lake", alter_type=False
            )

        def alter_column_type(self, n, c, *, old=None):
            if not self.capabilities.alter_type:
                raise UnsupportedOperation("alter_column_type is not supported on lake")
            return super().alter_column_type(n, c, old=old)

        def drop_constraint(self, n, kind, name):
            raise UnsupportedOperation("drop_constraint is not supported on lake")

    catalog_dict = {
        "metadata": manifest_types.new_metadata(),
        "project_name": None,
        "target_name": "dev",
        "adapter_type": "duckdb",
        "defaults": {"enforcement": "auto", "strict_constraints": False},
        "nodes": {
            "table.core.customer": _node(
                "table.core.customer", "table", None, "customer",
                [_column("id", "integer", "INTEGER")], [], None,
            ),
            "table.core.orders": _node(
                "table.core.orders", "table", None, "orders",
                [
                    _column("id", "integer", "INTEGER"),
                    _column("amount", "decimal(10,2)", "DECIMAL(10,2)"),
                ],
                [_fk("fk_o_c", ["id"], "table.core.customer", ["id"])],
                None,
            ),
        },
    }

    manifest_dict = {
        "metadata": manifest_types.new_metadata(),
        "project_name": "shop",
        "target_name": "dev",
        "adapter_type": "duckdb",
        "defaults": {"enforcement": "auto", "strict_constraints": False},
        "nodes": {
            "entity.shop.customer": _node(
                "entity.shop.customer", "entity", "shop", "customer",
                [_column("id", "integer")], [], "models/customer.yml",
            ),
            "entity.shop.orders": _node(
                "entity.shop.orders", "entity", "shop", "orders",
                [
                    _column("id", "integer"),
                    _column("amount", "decimal(12,2)"),
                ],
                [_fk("fk_o_c", ["id"], "entity.shop.customer", ["id"])],
                "models/orders.yml",
            ),
        },
    }

    catalog = manifest_types.manifest_from_dict(catalog_dict)
    manifest = manifest_types.manifest_from_dict(manifest_dict)
    dialect = LakeDialect()

    with pytest.raises(Exception) as excinfo:
        migration_planner.plan(manifest, catalog, dialect)

    err = excinfo.value
    assert isinstance(err, migration_planner.PlanError), repr(err)
    assert not isinstance(err, UnsupportedOperation), repr(err)
    assert list(field(err, "messages")) == [
        "core.orders: cannot rebuild on lake: drop_constraint is not supported on lake"
    ]