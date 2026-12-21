# hotdocs-criterion: sha256:ca9eacd49c6213687c5bb64d866ff14a6dfe7021dde935d49dd37ecafaa51d42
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


def _column(name, type_text, nullable=True, physical=None):
    meta = {}
    if physical is not None:
        meta["physical_type"] = physical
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


def _node(unique_id, resource_type, package, name, columns, checks, original_file_path):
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
        "foreign_keys": [],
        "checks": checks,
        "indexes": [],
        "physical": {},
        "grants": [],
        "renamed_from": None,
        "original_file_path": original_file_path,
    }


def _metadata():
    return {
        "dmt_schema_version": 1,
        "dmt_version": "0.0.0",
        "generated_at": "2026-11-16T10:00:00Z",
        "invocation_id": "test-invocation",
    }


def test_ac_diff_012_changes_sorted_and_messages_name_relation():
    manifest_types = _load_dep("manifest-types")
    dialect_core = _load_dep("dialect-core")

    check = {"name": "ck_a_id", "expression": "id >= 0", "enforcement": "auto"}

    entity_a = _node(
        "entity.shop.a", "entity", "shop", "a",
        [_column("id", "bigint", nullable=False), _column("z", "bigint", nullable=True)],
        [check],
        "models/a.yml",
    )
    entity_b = _node(
        "entity.shop.b", "entity", "shop", "b",
        [_column("id", "bigint", nullable=False)],
        [],
        "models/b.yml",
    )
    manifest_dict = {
        "metadata": _metadata(),
        "project_name": "shop",
        "target_name": "dev",
        "adapter_type": "duckdb",
        "defaults": {"enforcement": "auto", "strict_constraints": False},
        "nodes": {"entity.shop.a": entity_a, "entity.shop.b": entity_b},
    }

    table_a = _node(
        "table.core.a", "table", None, "a",
        [
            _column("id", "bigint", nullable=False, physical="BIGINT"),
            _column("a", "bigint", nullable=True, physical="BIGINT"),
        ],
        [],
        None,
    )
    catalog_dict = {
        "metadata": _metadata(),
        "project_name": None,
        "target_name": "dev",
        "adapter_type": "duckdb",
        "defaults": {"enforcement": "auto", "strict_constraints": False},
        "nodes": {"table.core.a": table_a},
    }

    manifest = manifest_types.manifest_from_dict(manifest_dict)
    catalog = manifest_types.manifest_from_dict(catalog_dict)
    dialect = dialect_core.BaseDialect()

    modes = {
        "entity.shop.a": {"ck_a_id": "native"},
        "entity.shop.b": {},
    }

    result = diff_engine.diff(manifest, catalog, dialect, modes)
    changes = list(field(result, "changes"))

    observed = [(field(c, "relation_key"), field(c, "kind")) for c in changes]
    assert observed == [
        ("core.a", "add_column"),
        ("core.a", "drop_column"),
        ("core.a", "add_constraint"),
        ("core.b", "create_table"),
    ], observed

    assert field(changes[0], "column") == "z"
    assert field(changes[1], "column") == "a"

    for c in changes:
        rk = field(c, "relation_key")
        msg = field(c, "message")
        assert isinstance(msg, str)
        assert rk in msg, (rk, msg)