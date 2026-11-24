# hotdocs-criterion: sha256:48bfcbf9e19976a8a2e914c6e0ce1f3c35f3447e01f0a20b0f9918dce71bf419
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
    return next(p for p in Path(diff_engine.__file__).resolve().parents if p.name == "gen")


def load_dep(slug):
    module_name = slug.replace("-", "_")
    base = _gen_dir() / slug
    flat = base / (module_name + ".py")
    path = flat if flat.is_file() else base / module_name / "__init__.py"
    path = path.resolve()
    existing = sys.modules.get(module_name)
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file and Path(existing_file).resolve() == path:
            return existing
    return load_module(str(path), module_name)


def _metadata():
    return {
        "dmt_schema_version": 1,
        "dmt_version": "0.1.0",
        "generated_at": "2026-11-16T10:00:00Z",
        "invocation_id": "test-invocation",
    }


def _column(name, type_text="bigint", nullable=False):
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


def _manifest_dict(project_name, nodes):
    return {
        "metadata": _metadata(),
        "project_name": project_name,
        "target_name": "dev",
        "adapter_type": "duckdb",
        "defaults": {"enforcement": "auto", "strict_constraints": False},
        "nodes": {n["unique_id"]: n for n in nodes},
    }


def _catalog_node(name):
    return _node("table.core." + name, "table", None, name, "core", None)


def test_ac_diff_002_drop_previous_unmanaged_and_audit_ignored():
    manifest_types = load_dep("manifest-types")
    dialect_core = load_dep("dialect-core")

    previous = manifest_types.manifest_from_dict(
        _manifest_dict(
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
    )
    catalog = manifest_types.manifest_from_dict(
        _manifest_dict(
            None,
            [
                _catalog_node("old_orders"),
                _catalog_node("legacy"),
                _catalog_node("dmt_audit"),
                _catalog_node("dmt_deploy_lock"),
            ],
        )
    )
    manifest = manifest_types.manifest_from_dict(_manifest_dict("shop", []))

    dialect = dialect_core.BaseDialect()

    result = diff_engine.diff(manifest, catalog, dialect, {}, previous=previous)

    changes = list(field(result, "changes"))
    drops = [c for c in changes if field(c, "kind") == "drop_table"]
    assert len(drops) == 1, changes
    drop = drops[0]
    assert field(drop, "relation_key") == "core.old_orders"
    assert field(drop, "classification") == "destructive"
    assert field(drop, "unique_id") == "table.core.old_orders"

    unmanaged = list(field(result, "unmanaged"))
    assert unmanaged == ["core.legacy"]

    audit_names = ("dmt_audit", "dmt_deploy_lock")
    for change in changes:
        texts = [
            str(field(change, "unique_id")),
            str(field(change, "relation_key")),
            str(field(change, "message")),
            str(field(change, "detail")),
        ]
        for text in texts:
            for audit in audit_names:
                assert audit not in text, (audit, change)
    for entry in unmanaged:
        for audit in audit_names:
            assert audit not in str(entry)
    for warning in list(field(result, "warnings")):
        for audit in audit_names:
            assert audit not in str(warning), (audit, warning)