# hotdocs-criterion: sha256:50d7ac02e2aae8a9230d840c97f565d80ecd61ddea1ad70a98c9602e7d6d14dc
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


def _entity(uid, name, grants):
    return {
        "unique_id": uid,
        "resource_type": "entity",
        "package": "shop",
        "name": name,
        "database": None,
        "schema": "core",
        "source_name": None,
        "description": "",
        "subject_area": None,
        "tags": [],
        "owner": None,
        "meta": {},
        "columns": [
            {
                "name": "id",
                "type": "bigint",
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
        ],
        "primary_key": None,
        "unique_keys": [],
        "foreign_keys": [],
        "checks": [],
        "indexes": [],
        "physical": {},
        "grants": grants,
        "renamed_from": None,
        "original_file_path": "models/" + name + ".yml",
    }


def _catalog_table(name):
    return {
        "unique_id": "table.core." + name,
        "resource_type": "table",
        "package": None,
        "name": name,
        "database": None,
        "schema": "core",
        "source_name": None,
        "description": "",
        "subject_area": None,
        "tags": [],
        "owner": None,
        "meta": {},
        "columns": [
            {
                "name": "id",
                "type": "bigint",
                "nullable": False,
                "default": None,
                "identity": False,
                "description": "",
                "classification": None,
                "tags": [],
                "accepted_values": None,
                "meta": {"physical_type": "BIGINT"},
                "renamed_from": None,
            }
        ],
        "primary_key": None,
        "unique_keys": [],
        "foreign_keys": [],
        "checks": [],
        "indexes": [],
        "physical": {},
        "grants": [],
        "renamed_from": None,
        "original_file_path": None,
    }


def _manifest(mt, nodes, project_name="shop"):
    return mt.manifest_from_dict(
        {
            "metadata": mt.new_metadata(),
            "project_name": project_name,
            "target_name": "dev",
            "adapter_type": "postgres",
            "defaults": {"enforcement": "auto", "strict_constraints": False},
            "nodes": {field(n, "unique_id") if not isinstance(n, dict) else n["unique_id"]: n for n in nodes},
        }
    )


def _grant_pairs(changes, uid):
    out = set()
    for c in changes:
        if field(c, "unique_id") != uid:
            continue
        kind = field(c, "kind")
        if kind in ("grant", "revoke"):
            detail = field(c, "detail")
            out.add((kind, field(detail, "privilege"), field(detail, "role")))
    return out


def test_ac_diff_010_grants_compared_against_previous():
    mt = _load_dep("manifest-types")
    dc = _load_dep("dialect-core")

    dialect = dc.BaseDialect()
    assert field(dialect.capabilities, "grants") is True

    existing_uid = "entity.shop.orders"
    new_uid = "entity.shop.customers"

    desired = _manifest(
        mt,
        [
            _entity(existing_uid, "orders", [{"privilege": "select", "to": ["analyst", "auditor"]}]),
            _entity(new_uid, "customers", [{"privilege": "select", "to": ["analyst"]}]),
        ],
    )
    previous = _manifest(
        mt,
        [_entity(existing_uid, "orders", [{"privilege": "select", "to": ["analyst", "intern"]}])],
    )
    catalog = _manifest(mt, [_catalog_table("orders")], project_name=None)

    modes = {existing_uid: {}, new_uid: {}}

    result = diff_engine.diff(desired, catalog, dialect, modes, previous=previous)
    changes = list(field(result, "changes"))

    # Existing entity: grant select auditor, revoke select intern, nothing else grant-related.
    assert _grant_pairs(changes, existing_uid) == {
        ("grant", "select", "auditor"),
        ("revoke", "select", "intern"),
    }
    existing_kinds = [field(c, "kind") for c in changes if field(c, "unique_id") == existing_uid]
    assert "create_table" not in existing_kinds

    # New entity: create_table plus grant select analyst.
    new_kinds = [field(c, "kind") for c in changes if field(c, "unique_id") == new_uid]
    assert "create_table" in new_kinds
    assert _grant_pairs(changes, new_uid) == {("grant", "select", "analyst")}

    for c in changes:
        if field(c, "kind") in ("grant", "revoke"):
            assert field(c, "classification") == "safe"