# hotdocs-criterion: sha256:b48b51b0b0cdacc0d5a66865d0badd96c2ce7fa91954cf3d530dbcd35f8683b1
import dataclasses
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
    return next(
        p for p in Path(diff_engine.__file__).resolve().parents if p.name == "gen"
    )


def _load_dep(slug):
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


def _node(unique_id, resource_type, package, name, schema, columns,
          foreign_keys=None, original_file_path=None):
    return {
        "unique_id": unique_id,
        "resource_type": resource_type,
        "package": package,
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
        "primary_key": None,
        "unique_keys": [],
        "foreign_keys": foreign_keys or [],
        "checks": [],
        "indexes": [],
        "physical": {},
        "grants": [],
        "renamed_from": None,
        "original_file_path": original_file_path,
    }


def _col(name, type_text, nullable, physical=None):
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


def _fk(name, columns, ref_unique_id, referenced_columns, enforcement="auto"):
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


def _build_inputs(mt):
    desired = {
        "metadata": mt.new_metadata(),
        "project_name": "shop",
        "target_name": "dev",
        "adapter_type": "postgres",
        "defaults": {"enforcement": "auto", "strict_constraints": False},
        "nodes": {
            "entity.shop.customer": _node(
                "entity.shop.customer", "entity", "shop", "customer", "core",
                [_col("id", "bigint", False)],
                original_file_path="models/customer.yml",
            ),
            "entity.shop.orders": _node(
                "entity.shop.orders", "entity", "shop", "orders", "core",
                [
                    _col("id", "bigint", False),
                    _col("customer_id", "bigint", True),
                    _col("region_id", "bigint", True),
                ],
                foreign_keys=[
                    _fk("fk_orders_customer", ["customer_id"],
                        "entity.shop.customer", ["id"], enforcement="test"),
                ],
                original_file_path="models/orders.yml",
            ),
        },
    }
    catalog = {
        "metadata": mt.new_metadata(),
        "project_name": None,
        "target_name": "dev",
        "adapter_type": "postgres",
        "defaults": {"enforcement": "auto", "strict_constraints": False},
        "nodes": {
            "table.core.customer": _node(
                "table.core.customer", "table", None, "customer", "core",
                [_col("id", "bigint", False, "BIGINT")],
            ),
            "table.core.region": _node(
                "table.core.region", "table", None, "region", "core",
                [_col("id", "bigint", False, "BIGINT")],
            ),
            "table.core.orders": _node(
                "table.core.orders", "table", None, "orders", "core",
                [
                    _col("id", "bigint", False, "BIGINT"),
                    _col("customer_id", "bigint", True, "BIGINT"),
                    _col("region_id", "bigint", True, "BIGINT"),
                ],
                foreign_keys=[
                    _fk("orders_customer_id_fkey", ["customer_id"],
                        "table.core.customer", ["id"]),
                    _fk("stray_fk", ["region_id"],
                        "table.core.region", ["id"]),
                ],
            ),
        },
    }
    return mt.manifest_from_dict(desired), mt.manifest_from_dict(catalog)


def _dialect(dc, drop_constraint):
    d = dc.BaseDialect(quoting=False)
    d.capabilities = dataclasses.replace(d.capabilities, drop_constraint=drop_constraint)
    return d


def _modes():
    return {
        "entity.shop.customer": {},
        "entity.shop.orders": {"fk_orders_customer": "test"},
    }


def _changes_of(change_set, kind):
    return [c for c in field(change_set, "changes") if field(c, "kind") == kind]


def _drop_names(change_set):
    return sorted(
        field(field(c, "detail"), "name")
        for c in _changes_of(change_set, "drop_constraint")
    )


def test_ac_diff_014_test_mode_fk_kept_when_drop_constraint_unsupported():
    mt = _load_dep("manifest-types")
    dc = _load_dep("dialect-core")

    manifest, catalog = _build_inputs(mt)
    result = diff_engine.diff(manifest, catalog, _dialect(dc, False), _modes())

    drops = _changes_of(result, "drop_constraint")
    assert len(drops) == 1, [field(c, "message") for c in drops]
    assert field(field(drops[0], "detail"), "name") == "stray_fk"
    assert _changes_of(result, "add_constraint") == []

    manifest2, catalog2 = _build_inputs(mt)
    result2 = diff_engine.diff(manifest2, catalog2, _dialect(dc, True), _modes())

    names = _drop_names(result2)
    assert "orders_customer_id_fkey" in names
    assert "stray_fk" in names