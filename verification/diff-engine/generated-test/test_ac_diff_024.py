# hotdocs-criterion: sha256:7eaed1ad3c4375e1b9856197e122e05110c790b7903375308046332454b5b821
"""AC-DIFF-024: a native accepted_values check that widens a dropped catalog
check carries detail.widens; the drop_constraint has no widens key."""

import dataclasses
import importlib.util
import os
import sys
from pathlib import Path

import diff_engine


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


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


def _column(name, type_text):
    return {
        "name": name, "type": type_text, "nullable": True, "default": None,
        "identity": False, "description": "", "classification": None, "tags": [],
        "accepted_values": None, "meta": {}, "renamed_from": None,
    }


def _node(unique_id, resource_type, package, columns, checks, path):
    return {
        "unique_id": unique_id, "resource_type": resource_type, "package": package,
        "name": "t", "database": None, "schema": "core", "source_name": None,
        "description": "", "subject_area": None, "tags": [], "owner": None, "meta": {},
        "columns": columns, "primary_key": None, "unique_keys": [], "foreign_keys": [],
        "checks": checks, "indexes": [], "physical": {}, "grants": [], "renamed_from": None,
        "original_file_path": path,
    }


def _manifest(project_name, nodes):
    return {
        "metadata": {"dmt_schema_version": 1, "dmt_version": "0.0.0",
                     "generated_at": "2026-11-16T10:00:00Z", "invocation_id": "x"},
        "project_name": project_name, "target_name": "dev", "adapter_type": "duckdb",
        "defaults": {"enforcement": "auto", "strict_constraints": False},
        "nodes": nodes,
    }


def test_accepted_values_checks_widen_dropped_catalog_checks():
    manifest_types = _dep("manifest-types")
    dialect_core = _dep("dialect-core")

    kind = _column("kind", "string")
    kind["accepted_values"] = ["b", "a", "it's"]
    lvl = _column("lvl", "integer")
    lvl["accepted_values"] = [1, 2, 3]
    entity = _node("entity.shop.t", "entity", "shop", [kind, lvl], [], "models/t.yml")
    manifest = manifest_types.manifest_from_dict(
        _manifest("shop", {"entity.shop.t": entity}))

    cat_kind = _column("kind", "string")
    cat_kind["meta"] = {"physical_type": "VARCHAR"}
    cat_lvl = _column("lvl", "integer")
    cat_lvl["meta"] = {"physical_type": "INTEGER"}
    table = _node(
        "table.core.t", "table", None, [cat_kind, cat_lvl],
        [
            {"name": "t_kind_check", "expression": "(kind IN ('a', 'it''s'))",
             "enforcement": "auto"},
            {"name": "t_lvl_check", "expression": "(lvl IN (1, 2))",
             "enforcement": "auto"},
        ],
        None,
    )
    catalog = manifest_types.manifest_from_dict(
        _manifest(None, {"table.core.t": table}))

    dialect = dialect_core.BaseDialect()
    dialect.capabilities = dataclasses.replace(dialect.capabilities, constraint_names=False)
    assert dialect.capabilities.constraint_names is False

    modes = {"entity.shop.t": {"ck_t_kind_values": "native", "ck_t_lvl_values": "native"}}

    result = diff_engine.diff(manifest, catalog, dialect, modes)
    changes = list(field(result, "changes"))

    def adds(name):
        return [c for c in changes
                if field(c, "kind") == "add_constraint" and field(c, "constraint") == name]

    def drops(catalog_name):
        return [c for c in changes
                if field(c, "kind") == "drop_constraint"
                and field(c, "detail").get("name") == catalog_name]

    kind_adds = adds("ck_t_kind_values")
    assert len(kind_adds) == 1, changes
    assert field(kind_adds[0], "detail").get("widens") == "t_kind_check"

    lvl_adds = adds("ck_t_lvl_values")
    assert len(lvl_adds) == 1, changes
    assert field(lvl_adds[0], "detail").get("widens") == "t_lvl_check"

    for catalog_name in ("t_kind_check", "t_lvl_check"):
        found = drops(catalog_name)
        assert len(found) == 1, (catalog_name, changes)
        assert "widens" not in field(found[0], "detail")