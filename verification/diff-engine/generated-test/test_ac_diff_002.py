# hotdocs-criterion: sha256:ef03b02e31b1bbb0e1cea73e1d347bd1e27d2ad8d0f16c95bbc59a3e2d8b1282
"""AC-DIFF-002: drop_table for a previously managed relation, unmanaged list,
audit tables ignored entirely."""

import importlib.util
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
    flat = base / (module_name + ".py")
    path = flat if flat.is_file() else base / module_name / "__init__.py"
    existing = sys.modules.get(module_name)
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file and Path(existing_file).resolve() == path.resolve():
            return existing
    return load_module(str(path), module_name)


def _column(name, type_text="bigint", nullable=True):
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
        "meta": {},
        "renamed_from": None,
    }


def _node(unique_id, resource_type, package, name, schema, original_file_path):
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


def test_ac_diff_002_drop_previous_unmanaged_rest_and_ignore_audit_tables():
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
                "old_orders",
                "core",
                "models/old_orders.yml",
            )
        ],
    )

    catalog = _manifest(
        mt,
        None,
        [
            _node("table.core.old_orders", "table", None, "old_orders", "core", None),
            _node("table.core.legacy", "table", None, "legacy", "core", None),
            _node("table.core.dmt_audit", "table", None, "dmt_audit", "core", None),
            _node(
                "table.core.dmt_deploy_lock",
                "table",
                None,
                "dmt_deploy_lock",
                "core",
                None,
            ),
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

    # Nothing else touches old_orders or legacy beyond the single drop.
    others = [c for c in changes if c is not drop]
    for c in others:
        assert field(c, "relation_key") not in ("core.old_orders", "core.legacy"), c

    assert unmanaged == ["core.legacy"]

    audit_names = ("dmt_audit", "dmt_deploy_lock")
    for c in changes:
        text = " ".join(
            str(field(c, name))
            for name in (
                "kind",
                "unique_id",
                "relation_key",
                "column",
                "constraint",
                "detail",
                "message",
            )
        )
        for audit in audit_names:
            assert audit not in text, c
    for entry in unmanaged:
        for audit in audit_names:
            assert audit not in str(entry)
    for w in warnings:
        for audit in audit_names:
            assert audit not in str(w), w