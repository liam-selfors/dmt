# hotdocs-criterion: sha256:09224e605eb70c3be1439b8a99fdd078c3520dace59948726607fcfcef17311f
"""AC-DIFF-030 (R-DIFF-017): a catalog column spelled exactly like the desired
name wins over one differing only in case, so with catalog columns "Email"
string and email integer, and desired Email string and email integer, diff
reports no change to either column."""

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


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _node(mt, unique_id, resource_type, columns, original_file_path):
    return mt.Node(
        unique_id=unique_id,
        resource_type=resource_type,
        package="shop" if resource_type == "entity" else None,
        name="t",
        database=None,
        schema="core",
        source_name=None,
        description="",
        subject_area=None,
        tags=[],
        owner=None,
        meta={},
        columns=columns,
        primary_key=None,
        unique_keys=[],
        foreign_keys=[],
        checks=[],
        indexes=[],
        physical={},
        grants=[],
        renamed_from=None,
        original_file_path=original_file_path,
    )


def _column(mt, name, type_text):
    return mt.Column(
        name=name,
        type=type_text,
        nullable=True,
        default=None,
        identity=False,
        description="",
        classification=None,
        tags=[],
        accepted_values=None,
        meta={},
        renamed_from=None,
    )


def _manifest(mt, project_name, nodes):
    return mt.Manifest(
        metadata=mt.new_metadata(),
        project_name=project_name,
        target_name="dev",
        adapter_type="duckdb",
        defaults={"enforcement": "auto", "strict_constraints": False},
        nodes=nodes,
    )


def test_ac_diff_030_exact_spelling_wins_no_column_change():
    mt = _load_dep("manifest-types")
    dc = _load_dep("dialect-core")

    entity = _node(
        mt,
        "entity.shop.t",
        "entity",
        [_column(mt, "Email", "string"), _column(mt, "email", "integer")],
        "models/t.yml",
    )
    table = _node(
        mt,
        "table.core.t",
        "table",
        [_column(mt, "Email", "string"), _column(mt, "email", "integer")],
        None,
    )

    manifest = _manifest(mt, "shop", {"entity.shop.t": entity})
    catalog = _manifest(mt, None, {"table.core.t": table})

    dialect = dc.BaseDialect()
    modes = {"entity.shop.t": {}}

    result = diff_engine.diff(manifest, catalog, dialect, modes)

    changes = list(field(result, "changes"))
    column_changes = [
        c for c in changes
        if field(c, "column") is not None and str(field(c, "column")).lower() == "email"
    ]
    assert column_changes == [], (
        "expected no change to either column, got: "
        + repr([(field(c, "kind"), field(c, "column"), field(c, "message")) for c in column_changes])
    )

    column_kinds = {
        "add_column", "drop_column", "rename_column", "alter_column_type",
        "alter_column_nullable", "alter_column_default", "alter_column_comment",
        "rebuild_table", "create_table", "drop_table",
    }
    t_changes = [
        c for c in changes
        if field(c, "relation_key") == "core.t" and field(c, "kind") in column_kinds
    ]
    assert t_changes == [], (
        "expected no column-affecting change on core.t, got: "
        + repr([(field(c, "kind"), field(c, "column"), field(c, "message")) for c in t_changes])
    )