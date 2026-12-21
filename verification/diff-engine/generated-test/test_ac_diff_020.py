# hotdocs-criterion: sha256:eef8cbff92b65f160ac45d4b81a335388f9dc437c19274d6d46c1e4d1f841fcf
"""AC-DIFF-020: native/informational constraints are matched before test ones.

Covers: R-DIFF-006 R-DIFF-008
"""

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


def _candidate_gen_dirs():
    seen = []
    starts = []
    try:
        starts.append(Path(diff_engine.__file__).resolve())
    except Exception:
        pass
    starts.append(Path(os.getcwd()).resolve())
    starts.append(Path(__file__).resolve())
    for start in starts:
        chain = [start] + list(start.parents)
        for p in chain:
            if p.name == "gen" and p not in seen:
                seen.append(p)
            g = p / "gen"
            if g.is_dir() and g not in seen:
                seen.append(g)
    return seen


def _dependency_path(slug):
    module_name = slug.replace("-", "_")
    for gen in _candidate_gen_dirs():
        base = gen / slug
        flat = base / (module_name + ".py")
        if flat.is_file():
            return flat
        pkg = base / module_name / "__init__.py"
        if pkg.is_file():
            return pkg
    raise AssertionError("dependency not found: " + slug)


def _dependency(slug):
    module_name = slug.replace("-", "_")
    path = _dependency_path(slug)
    existing = sys.modules.get(module_name)
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file and os.path.realpath(existing_file) == os.path.realpath(
            str(path)
        ):
            return existing
    return load_module(str(path), module_name)


METADATA = {
    "dmt_schema_version": 1,
    "dmt_version": "0.0.0",
    "generated_at": "2026-11-16T10:00:00Z",
    "invocation_id": "test-invocation",
}

ENTITY_ID = "entity.shop.t"
TABLE_ID = "table.core.t"


def _column():
    return {
        "name": "id",
        "type": "integer",
        "nullable": False,
        "default": None,
        "identity": False,
        "description": "",
        "classification": None,
        "tags": [],
        "accepted_values": None,
        "meta": {},
        "renamed_from": None,
    }


def _node(unique_id, resource_type, package, original_file_path,
          checks=None, unique_keys=None, column_meta=None):
    col = _column()
    if column_meta:
        col["meta"] = dict(column_meta)
    return {
        "unique_id": unique_id,
        "resource_type": resource_type,
        "package": package,
        "name": "t",
        "database": None,
        "schema": "core",
        "source_name": None,
        "description": "",
        "subject_area": None,
        "tags": [],
        "owner": None,
        "meta": {},
        "columns": [col],
        "primary_key": None,
        "unique_keys": list(unique_keys or []),
        "foreign_keys": [],
        "checks": list(checks or []),
        "indexes": [],
        "physical": {},
        "grants": [],
        "renamed_from": None,
        "original_file_path": original_file_path,
    }


def _manifest(project_name, node):
    manifest_types = _dependency("manifest-types")
    return manifest_types.manifest_from_dict(
        {
            "metadata": dict(METADATA),
            "project_name": project_name,
            "target_name": "dev",
            "adapter_type": "duckdb",
            "defaults": {"enforcement": "auto", "strict_constraints": False},
            "nodes": {node["unique_id"]: node},
        }
    )


def _dialect():
    dialect_core = _dependency("dialect-core")
    dialect = dialect_core.BaseDialect()
    caps = dataclasses.replace(
        dialect.capabilities, constraint_names=False, drop_constraint=False
    )
    dialect.capabilities = caps
    assert dialect.capabilities.constraint_names is False
    assert dialect.capabilities.drop_constraint is False
    return dialect


def _changes(change_set):
    return list(field(change_set, "changes"))


def _describe(changes):
    out = []
    for c in changes:
        out.append(
            (
                field(c, "kind"),
                field(c, "unique_id"),
                field(c, "constraint"),
                field(c, "detail"),
            )
        )
    return out


def test_checks_native_matched_before_test_no_change():
    desired_node = _node(
        ENTITY_ID,
        "entity",
        "shop",
        "models/t.yml",
        checks=[
            {"name": "ck_t", "expression": "id > 0", "enforcement": "auto"},
            {"name": "ck_n", "expression": "(id > 0)", "enforcement": "auto"},
        ],
    )
    catalog_node = _node(
        TABLE_ID,
        "table",
        None,
        None,
        checks=[
            {"name": "sys_c0001", "expression": "(id > 0)", "enforcement": "auto"},
        ],
        column_meta={"physical_type": "INTEGER"},
    )
    manifest = _manifest("shop", desired_node)
    catalog = _manifest(None, catalog_node)
    modes = {ENTITY_ID: {"ck_t": "test", "ck_n": "native"}}

    result = diff_engine.diff(manifest, catalog, _dialect(), modes)

    changes = _changes(result)
    assert changes == [], _describe(changes)


def test_unique_keys_native_matched_before_test_no_change():
    desired_node = _node(
        ENTITY_ID,
        "entity",
        "shop",
        "models/t.yml",
        unique_keys=[
            {"name": "uq_t", "columns": ["id"], "enforcement": "auto"},
            {"name": "uq_n", "columns": ["id"], "enforcement": "auto"},
        ],
    )
    catalog_node = _node(
        TABLE_ID,
        "table",
        None,
        None,
        unique_keys=[
            {"name": "sys_uq0001", "columns": ["id"], "enforcement": "auto"},
        ],
        column_meta={"physical_type": "INTEGER"},
    )
    manifest = _manifest("shop", desired_node)
    catalog = _manifest(None, catalog_node)
    modes = {ENTITY_ID: {"uq_t": "test", "uq_n": "native"}}

    result = diff_engine.diff(manifest, catalog, _dialect(), modes)

    changes = _changes(result)
    assert changes == [], _describe(changes)