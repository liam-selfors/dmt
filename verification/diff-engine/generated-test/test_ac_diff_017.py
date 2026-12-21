# hotdocs-criterion: sha256:fb322306a8b6082bf1e5ce2c01635010c1019948959b5b4a538a663ad5a29bec
import copy
import dataclasses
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


def _gen_candidates():
    seen = []
    here = Path(getattr(diff_engine, "__file__", "") or ".").resolve()
    for p in here.parents:
        if p.name == "gen" and p not in seen:
            seen.append(p)
    for p in here.parents:
        g = p / "gen"
        if g.is_dir() and g not in seen:
            seen.append(g)
    for p in [Path.cwd()] + list(Path.cwd().resolve().parents):
        g = p / "gen"
        if g.is_dir() and g not in seen:
            seen.append(g)
    return seen


def _dep_path(slug):
    module_name = slug.replace("-", "_")
    for gen in _gen_candidates():
        base = gen / slug
        flat = base / (module_name + ".py")
        if flat.is_file():
            return flat
        pkg = base / module_name / "__init__.py"
        if pkg.is_file():
            return pkg
    return None


_CACHE = {}


def _dep(slug):
    if slug in _CACHE:
        return _CACHE[slug]
    module_name = slug.replace("-", "_")
    existing = sys.modules.get(module_name)
    path = _dep_path(slug)
    if existing is not None:
        f = getattr(existing, "__file__", None)
        if path is None or (f and os.path.realpath(f) == os.path.realpath(str(path))):
            _CACHE[slug] = existing
            return existing
    if path is None:
        raise RuntimeError("cannot locate dependency " + slug)
    mod = load_module(str(path), module_name)
    _CACHE[slug] = mod
    return mod


ENTITY_ID = "entity.shop.t"
TABLE_ID = "table.core.t"


def _metadata():
    return {
        "dmt_schema_version": 1,
        "dmt_version": "0.1.0a1",
        "generated_at": "2026-11-16T10:00:00Z",
        "invocation_id": "00000000-0000-0000-0000-000000000000",
    }


def _column(name, nullable, physical=None):
    meta = {}
    if physical is not None:
        meta["physical_type"] = physical
    return {
        "name": name, "type": "integer", "nullable": nullable, "default": None,
        "identity": False, "description": "", "classification": None, "tags": [],
        "accepted_values": None, "meta": meta, "renamed_from": None,
    }


def _key(name, columns):
    return {"name": name, "columns": list(columns), "enforcement": "native"}


def _check(name, expression):
    return {"name": name, "expression": expression, "enforcement": "native"}


def _node(unique_id, resource_type, package, pk, checks, catalog):
    physical = "INTEGER" if catalog else None
    return {
        "unique_id": unique_id, "resource_type": resource_type, "package": package,
        "name": "t", "database": None, "schema": "core", "source_name": None,
        "description": "", "subject_area": None, "tags": [], "owner": None, "meta": {},
        "columns": [_column("id", False, physical), _column("hours", True, physical)],
        "primary_key": pk, "unique_keys": [], "foreign_keys": [],
        "checks": checks, "indexes": [], "physical": {}, "grants": [],
        "renamed_from": None,
        "original_file_path": None if catalog else "models/t.yml",
    }


def _manifest(pk, checks):
    d = {
        "metadata": _metadata(), "project_name": "shop", "target_name": "dev",
        "adapter_type": "postgres",
        "defaults": {"enforcement": "auto", "strict_constraints": False},
        "nodes": {ENTITY_ID: _node(ENTITY_ID, "entity", "shop", pk, checks, False)},
    }
    return _dep("manifest-types").manifest_from_dict(d)


def _catalog(pk, checks):
    d = {
        "metadata": _metadata(), "project_name": None, "target_name": "dev",
        "adapter_type": "postgres",
        "defaults": {"enforcement": "auto", "strict_constraints": False},
        "nodes": {TABLE_ID: _node(TABLE_ID, "table", None, pk, checks, True)},
    }
    return _dep("manifest-types").manifest_from_dict(d)


def _dialect(constraint_names):
    dialect_core = _dep("dialect-core")
    d = dialect_core.BaseDialect()
    caps = d.capabilities
    try:
        new_caps = dataclasses.replace(caps, constraint_names=constraint_names)
    except Exception:
        new_caps = copy.deepcopy(caps)
        if isinstance(new_caps, dict):
            new_caps["constraint_names"] = constraint_names
        else:
            setattr(new_caps, "constraint_names", constraint_names)
    d.capabilities = new_caps
    return d


def _constraint_changes(cs):
    return [
        c for c in field(cs, "changes")
        if field(c, "kind") in ("add_constraint", "drop_constraint", "validate_constraint")
    ]


def test_check_changes_with_platform_generated_names():
    desired_check = _check("ck_t_hours", "hours > 0 and hours <= 20")
    manifest = _manifest(_key("pk_t", ["id"]), [desired_check])
    previous = _manifest(_key("pk_t", ["id"]), [_check("ck_t_hours", "hours > 0 and hours <= 20")])
    catalog = _catalog(
        _key("t_pkey", ["id"]),
        [_check("t_hours_check", "((hours > 0) AND (hours <= 24))")],
    )
    modes = {ENTITY_ID: {"pk_t": "native", "ck_t_hours": "native"}}

    cs = diff_engine.diff(manifest, catalog, _dialect(False), modes, previous=previous)

    check_changes = [
        c for c in _constraint_changes(cs) if field(c, "constraint_kind") == "check"
    ]
    adds = [c for c in check_changes if field(c, "kind") == "add_constraint"]
    drops = [c for c in check_changes if field(c, "kind") == "drop_constraint"]
    assert len(adds) == 1, check_changes
    assert len(drops) == 1, check_changes
    assert len(check_changes) == 2, check_changes

    add = adds[0]
    assert field(add, "constraint") == "ck_t_hours"
    assert field(add, "detail") == {"mode": "native", "expression": "hours > 0 and hours <= 20"}
    assert field(add, "message") == "add check ck_t_hours on core.t: hours > 0 and hours <= 20"

    drop = drops[0]
    assert field(drop, "detail") == {
        "name": "t_hours_check",
        "expression": "((hours > 0) AND (hours <= 24))",
    }
    assert field(drop, "message") == (
        "drop check t_hours_check on core.t: ((hours > 0) AND (hours <= 24))"
    )


def test_changed_check_with_kept_names_drop_then_add():
    manifest = _manifest(_key("pk_t", ["id"]), [_check("ck_t_hours", "hours <= 20")])
    previous = _manifest(_key("pk_t", ["id"]), [_check("ck_t_hours", "hours <= 24")])
    catalog = _catalog(_key("pk_t", ["id"]), [_check("ck_t_hours", "(hours <= 24)")])
    modes = {ENTITY_ID: {"pk_t": "native", "ck_t_hours": "native"}}

    cs = diff_engine.diff(manifest, catalog, _dialect(True), modes, previous=previous)

    changes = _constraint_changes(cs)
    assert [field(c, "kind") for c in changes] == ["drop_constraint", "add_constraint"], changes
    assert field(changes[0], "message") == "drop check ck_t_hours on core.t: (hours <= 24)"
    assert field(changes[1], "message") == "add check ck_t_hours on core.t: hours <= 20"


def test_primary_key_add_keeps_plain_message():
    manifest = _manifest(_key("pk_t", ["id"]), [])
    previous = _manifest(_key("pk_t", ["id"]), [])
    catalog = _catalog(None, [])
    modes = {ENTITY_ID: {"pk_t": "native"}}

    cs = diff_engine.diff(manifest, catalog, _dialect(True), modes, previous=previous)

    adds = [
        c for c in _constraint_changes(cs)
        if field(c, "kind") == "add_constraint" and field(c, "constraint") == "pk_t"
    ]
    assert len(adds) == 1, field(cs, "changes")
    add = adds[0]
    assert field(add, "message") == "add primary_key pk_t on core.t"
    assert field(add, "detail") == {"mode": "native"}