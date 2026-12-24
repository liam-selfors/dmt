# hotdocs-criterion: sha256:53415b16d878f35a78ba5b6188d2be3ebb351b95a0a5e230156000d202d33f35
"""AC-DIFF-030 (covers R-DIFF-017).

Given a BaseDialect and catalog table core.t with columns "Email" string and
email integer, and desired table core.t with columns Email string and email
integer, when diff is called, then there is no change to either column.
"""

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
    return next(
        p for p in Path(diff_engine.__file__).resolve().parents if p.name == "gen"
    )


def load_dependency(slug):
    module_name = slug.replace("-", "_")
    base = _gen_dir() / slug
    flat = base / (module_name + ".py")
    path = flat if flat.is_file() else base / module_name / "__init__.py"
    existing = sys.modules.get(module_name)
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file and os.path.realpath(existing_file) == os.path.realpath(
            str(path)
        ):
            return existing
    return load_module(str(path), module_name)


def _column(name, type_text, physical):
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
        "meta": {"physical_type": physical} if physical is not None else {},
        "renamed_from": None,
    }


def _node(unique_id, resource_type, package, columns, original_file_path):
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
        "columns": columns,
        "primary_key": None,
        "unique_keys": [],
        "foreign_keys": [],
        "checks": [],
        "indexes": [],
        "physical": {},
        "grants": [],
        "renamed_from": None,
        "original_file_path": original_file_path,
    }


def _manifest(mt, project_name, nodes):
    return mt.manifest_from_dict(
        {
            "metadata": mt.new_metadata(),
            "project_name": project_name,
            "target_name": "dev",
            "adapter_type": "postgres",
            "defaults": {"enforcement": "auto", "strict_constraints": False},
            "nodes": nodes,
        }
    )


def test_ac_diff_030_exact_spelling_wins_no_column_changes():
    mt = load_dependency("manifest-types")
    dc = load_dependency("dialect-core")

    dialect = dc.BaseDialect()

    catalog_node = _node(
        "table.core.t",
        "table",
        None,
        [
            _column("Email", "string", "VARCHAR"),
            _column("email", "integer", "INTEGER"),
        ],
        None,
    )
    catalog = _manifest(mt, None, {"table.core.t": catalog_node})

    desired_node = _node(
        "entity.shop.t",
        "entity",
        "shop",
        [
            _column("Email", "string", None),
            _column("email", "integer", None),
        ],
        "models/t.yml",
    )
    manifest = _manifest(mt, "shop", {"entity.shop.t": desired_node})

    modes = {"entity.shop.t": {}}

    result = diff_engine.diff(manifest, catalog, dialect, modes)

    changes = list(field(result, "changes"))

    column_changes = []
    for change in changes:
        column = field(change, "column")
        if column is not None and str(column).lower() == "email":
            column_changes.append(change)
    assert column_changes == [], (
        "expected no change to column Email or email, got: " + repr(column_changes)
    )

    # Neither column may be touched through a table-level replacement either.
    table_level = [
        field(c, "kind")
        for c in changes
        if field(c, "kind") in ("drop_table", "create_table", "rebuild_table")
    ]
    assert table_level == [], "unexpected table-level changes: " + repr(table_level)