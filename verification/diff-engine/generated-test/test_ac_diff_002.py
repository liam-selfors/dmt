# hotdocs-criterion: sha256:3dfe418064a5e468875e893c6bdbf429c494cb2ca1b02a7b3812fed807890329
import dataclasses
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


def _gen_dir():
    return next(p for p in Path(diff_engine.__file__).resolve().parents if p.name == "gen")


def _load_dep(slug):
    module_name = slug.replace("-", "_")
    base = _gen_dir() / slug
    flat = base / (module_name + ".py")
    path = flat if flat.is_file() else base / module_name / "__init__.py"
    existing = sys.modules.get(module_name)
    if existing is not None and getattr(existing, "__file__", None):
        if Path(existing.__file__).resolve() == path.resolve():
            return existing
    return load_module(str(path), module_name)


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def to_plain(value):
    if dataclasses.is_dataclass(value) and not isinstance(value, type):
        return {f.name: to_plain(getattr(value, f.name)) for f in dataclasses.fields(value)}
    if isinstance(value, dict):
        return {k: to_plain(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [to_plain(v) for v in value]
    return value


def _column(name, type_text, physical=None):
    return {
        "name": name,
        "type": type_text,
        "nullable": False,
        "default": None,
        "identity": False,
        "description": "",
        "classification": None,
        "tags": [],
        "accepted_values": None,
        "meta": {"physical_type": physical} if physical else {},
        "renamed_from": None,
    }


def _node(unique_id, resource_type, package, name, schema, columns, path):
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
        "foreign_keys": [],
        "checks": [],
        "indexes": [],
        "physical": {},
        "grants": [],
        "renamed_from": None,
        "original_file_path": path,
    }


def _manifest(mt, project_name, nodes):
    return mt.manifest_from_dict({
        "metadata": mt.new_metadata(),
        "project_name": project_name,
        "target_name": "dev",
        "adapter_type": "duckdb",
        "defaults": {"enforcement": "auto", "strict_constraints": False},
        "nodes": {n["unique_id"]: n for n in nodes},
    })


def _table(name):
    return _node(
        "table.core." + name, "table", None, name, "core",
        [_column("id", "bigint", "BIGINT")], None,
    )


def test_ac_diff_002_drop_previous_entity_unmanaged_and_audit_ignored():
    mt = _load_dep("manifest-types")
    dc = _load_dep("dialect-core")

    previous = _manifest(mt, "shop", [
        _node("entity.shop.old_orders", "entity", "shop", "old_orders", "core",
              [_column("id", "bigint")], "models/old_orders.yml"),
    ])
    catalog = _manifest(mt, None, [
        _table("old_orders"),
        _table("legacy"),
        _table("dmt_audit"),
        _table("dmt_deploy_lock"),
    ])
    manifest = _manifest(mt, "shop", [])

    dialect = dc.BaseDialect()
    result = diff_engine.diff(manifest, catalog, dialect, {}, previous=previous)

    changes = list(field(result, "changes"))
    drops = [c for c in changes if field(c, "kind") == "drop_table"]
    assert len(drops) == 1, to_plain(changes)
    drop = drops[0]
    assert field(drop, "relation_key") == "core.old_orders"
    assert field(drop, "classification") == "destructive"
    assert field(drop, "unique_id") == "table.core.old_orders"
    assert to_plain(field(drop, "detail")) == {}

    assert list(field(result, "unmanaged")) == ["core.legacy"]

    # Nothing mentions the audit tables, anywhere in the change set.
    text = repr(to_plain(changes)) + repr(to_plain(field(result, "warnings")))
    text += repr(list(field(result, "unmanaged")))
    assert "dmt_audit" not in text
    assert "dmt_deploy_lock" not in text

    # The unmanaged table is never changed.
    for c in changes:
        assert field(c, "relation_key") != "core.legacy"