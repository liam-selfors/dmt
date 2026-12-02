# hotdocs-criterion: sha256:2de5c398197279b827cfacb1eed68d920fab203bd9c0d7fd33acc73799253195
"""AC-DIFF-002: a previously managed table missing from the manifest is dropped,
other unmatched catalog tables are unmanaged, audit tables are ignored."""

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


def _load_dependency(slug):
    module_name = slug.replace("-", "_")
    base = _gen_dir() / slug
    path = base / (module_name + ".py")
    if not path.is_file():
        path = base / module_name / "__init__.py"
    existing = sys.modules.get(module_name)
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file and os.path.realpath(existing_file) == os.path.realpath(
            str(path)
        ):
            return existing
    return load_module(str(path), module_name)


def _column(name, type_text="bigint"):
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
        "meta": {},
        "renamed_from": None,
    }


def _node(unique_id, resource_type, package, schema, name, original_file_path):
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
        "columns": [_column("id")],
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
            "adapter_type": "duckdb",
            "defaults": {"enforcement": "auto", "strict_constraints": False},
            "nodes": {n["unique_id"]: n for n in nodes},
        }
    )


def _catalog_table(schema, name):
    return _node(
        "table." + schema + "." + name, "table", None, schema, name, None
    )


def test_drop_previous_entity_unmanaged_and_audit_tables_ignored():
    mt = _load_dependency("manifest-types")
    dc = _load_dependency("dialect-core")

    previous = _manifest(
        mt,
        "shop",
        [
            _node(
                "entity.shop.old_orders",
                "entity",
                "shop",
                "core",
                "old_orders",
                "models/old_orders.yml",
            )
        ],
    )
    catalog = _manifest(
        mt,
        None,
        [
            _catalog_table("core", "old_orders"),
            _catalog_table("core", "legacy"),
            _catalog_table("core", "dmt_audit"),
            _catalog_table("core", "dmt_deploy_lock"),
        ],
    )
    manifest = _manifest(mt, "shop", [])

    dialect = dc.BaseDialect()

    result = diff_engine.diff(manifest, catalog, dialect, {}, previous=previous)

    changes = list(field(result, "changes"))
    unmanaged = list(field(result, "unmanaged"))
    warnings = list(field(result, "warnings"))

    drops = [c for c in changes if field(c, "kind") == "drop_table"]
    assert len(drops) == 1, changes
    drop = drops[0]
    assert field(drop, "relation_key") == "core.old_orders"
    assert field(drop, "classification") == "destructive"
    assert field(drop, "unique_id") == "table.core.old_orders"

    assert unmanaged == ["core.legacy"]

    # core.legacy is never changed.
    for c in changes:
        assert field(c, "relation_key") != "core.legacy", c

    # Nothing mentions the audit tables.
    audit_names = ("dmt_audit", "dmt_deploy_lock")
    for c in changes:
        text = " ".join(
            [
                str(field(c, "relation_key")),
                str(field(c, "unique_id")),
                str(field(c, "message")),
                str(field(c, "detail")),
                str(field(c, "column")),
                str(field(c, "constraint")),
            ]
        )
        for audit in audit_names:
            assert audit not in text, c
    for entry in unmanaged:
        for audit in audit_names:
            assert audit not in str(entry)
    for w in warnings:
        for audit in audit_names:
            assert audit not in str(w), w