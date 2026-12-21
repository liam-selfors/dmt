# hotdocs-criterion: sha256:8f7c905db48bc48299ed16a62ec0f9ee155b7e6d237e2278b2eb48f015e4b2d8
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


def _column(name, type_text, nullable=True, meta=None):
    return {
        "name": name, "type": type_text, "nullable": nullable, "default": None,
        "identity": False, "description": "", "classification": None, "tags": [],
        "accepted_values": None, "meta": meta or {}, "renamed_from": None,
    }


def _node(unique_id, resource_type, package, name, schema, columns, grants, path):
    return {
        "unique_id": unique_id, "resource_type": resource_type, "package": package,
        "name": name, "database": None, "schema": schema, "source_name": None,
        "description": "", "subject_area": None, "tags": [], "owner": None, "meta": {},
        "columns": columns, "primary_key": None, "unique_keys": [], "foreign_keys": [],
        "checks": [], "indexes": [], "physical": {}, "grants": grants,
        "renamed_from": None, "original_file_path": path,
    }


def _manifest(mt, project_name, nodes):
    return mt.manifest_from_dict({
        "metadata": mt.new_metadata(),
        "project_name": project_name,
        "target_name": "dev",
        "adapter_type": "postgres",
        "defaults": {"enforcement": "auto", "strict_constraints": False},
        "nodes": {n["unique_id"]: n for n in nodes},
    })


def _grant_set(changes, uid):
    out = set()
    for c in changes:
        if field(c, "unique_id") != uid:
            continue
        kind = field(c, "kind")
        if kind in ("grant", "revoke"):
            detail = field(c, "detail")
            out.add((kind, str(detail["privilege"]).lower(), detail["role"]))
    return out


def test_ac_diff_010_grants_compared_against_previous():
    mt = _load_dep("manifest-types")
    dc = _load_dep("dialect-core")

    dialect = dc.BaseDialect()
    assert dialect.capabilities.grants is True

    existing_uid = "entity.shop.orders"
    new_uid = "entity.shop.customers"

    desired_existing = _node(
        existing_uid, "entity", "shop", "orders", "core",
        [_column("id", "bigint")],
        [{"privilege": "select", "to": ["analyst", "auditor"]}],
        "models/orders.yml",
    )
    desired_new = _node(
        new_uid, "entity", "shop", "customers", "core",
        [_column("id", "bigint")],
        [{"privilege": "select", "to": ["analyst"]}],
        "models/customers.yml",
    )
    manifest = _manifest(mt, "shop", [desired_existing, desired_new])

    previous_existing = _node(
        existing_uid, "entity", "shop", "orders", "core",
        [_column("id", "bigint")],
        [{"privilege": "select", "to": ["analyst", "intern"]}],
        "models/orders.yml",
    )
    previous = _manifest(mt, "shop", [previous_existing])

    catalog_table = _node(
        "table.core.orders", "table", None, "orders", "core",
        [_column("id", "bigint", meta={"physical_type": "BIGINT"})],
        [], None,
    )
    catalog = _manifest(mt, None, [catalog_table])

    modes = {existing_uid: {}, new_uid: {}}

    result = diff_engine.diff(manifest, catalog, dialect, modes, previous=previous)
    changes = field(result, "changes")

    assert _grant_set(changes, existing_uid) == {
        ("grant", "select", "auditor"),
        ("revoke", "select", "intern"),
    }

    new_kinds = [field(c, "kind") for c in changes if field(c, "unique_id") == new_uid]
    assert "create_table" in new_kinds
    assert _grant_set(changes, new_uid) == {("grant", "select", "analyst")}