# hotdocs-criterion: sha256:5c386ec45654d548b2c964b5cb35d84aeba406792a609a944490904c3cc56282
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


def _load_dep(slug):
    module_name = slug.replace("-", "_")
    base = _gen_dir() / slug
    flat = base / (module_name + ".py")
    path = flat if flat.is_file() else base / module_name / "__init__.py"
    resolved = str(path.resolve())
    existing = sys.modules.get(module_name)
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file and str(Path(existing_file).resolve()) == resolved:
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
        "columns": [_column("id", "bigint", False)],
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


def _catalog_table(name):
    return _node("table.core." + name, "table", None, name, "core", None)


def _mentions_audit(value):
    text = repr(value) if value is not None else ""
    return "dmt_audit" in text or "dmt_deploy_lock" in text


def test_ac_diff_002_drop_previous_entity_unmanaged_and_audit_ignored():
    mt = _load_dep("manifest-types")
    dc = _load_dep("dialect-core")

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
            _catalog_table("old_orders"),
            _catalog_table("legacy"),
            _catalog_table("dmt_audit"),
            _catalog_table("dmt_deploy_lock"),
        ],
    )
    manifest = _manifest(mt, "shop", [])

    dialect = dc.BaseDialect()
    result = diff_engine.diff(manifest, catalog, dialect, {}, previous=previous)

    changes = list(field(result, "changes"))
    drops = [c for c in changes if field(c, "kind") == "drop_table"]
    assert len(drops) == 1, changes
    drop = drops[0]
    assert field(drop, "relation_key") == "core.old_orders"
    assert field(drop, "classification") == "destructive"
    assert field(drop, "unique_id") == "table.core.old_orders"

    assert list(field(result, "unmanaged")) == ["core.legacy"]

    for change in changes:
        for name in ("unique_id", "relation_key", "message", "detail"):
            assert not _mentions_audit(field(change, name)), change
        assert field(change, "relation_key") != "core.legacy", change

    for warning in field(result, "warnings"):
        assert not _mentions_audit(warning), warning