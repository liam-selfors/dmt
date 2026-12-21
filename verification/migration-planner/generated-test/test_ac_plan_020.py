# hotdocs-criterion: sha256:3203b88ad6c1547ba34b9b8baf346cde02cb21c84e165d14cac77a56abe346de
import importlib.util
import re
import sys
from pathlib import Path

import pytest

import migration_planner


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
        p for p in Path(migration_planner.__file__).resolve().parents if p.name == "gen"
    )


def _module_path(base):
    module_name = base.name.replace("-", "_")
    flat = base / (module_name + ".py")
    if flat.is_file():
        return flat, module_name
    pkg = base / module_name / "__init__.py"
    if pkg.is_file():
        return pkg, module_name
    return None, module_name


def _load_dependency(slug):
    base = _gen_dir() / slug
    path, module_name = _module_path(base)
    assert path is not None, "dependency " + slug + " not found under gen/"
    existing = sys.modules.get(module_name)
    if existing is not None and getattr(existing, "__file__", None):
        if Path(existing.__file__).resolve() == path.resolve():
            return existing
    return load_module(str(path), module_name)


def _is_postgres_dialect(obj):
    return (
        obj is not None
        and getattr(obj, "name", None) == "postgres"
        and hasattr(obj, "rebuild_table")
        and hasattr(obj, "capabilities")
    )


def _dialect_from_module(module):
    for fname in ("get_dialect", "dialect_for", "load_dialect", "make_dialect", "dialect"):
        fn = getattr(module, fname, None)
        if callable(fn) and not isinstance(fn, type):
            for args in (("postgres",), ()):
                try:
                    d = fn(*args)
                except Exception:
                    continue
                if _is_postgres_dialect(d):
                    return d
    for attr in dir(module):
        obj = getattr(module, attr)
        if isinstance(obj, type) and getattr(obj, "__module__", None) == module.__name__:
            try:
                d = obj()
            except Exception:
                continue
            if _is_postgres_dialect(d):
                return d
    return None


def _postgres_dialect():
    gen = _gen_dir()
    candidates = sorted(p for p in gen.iterdir() if p.is_dir() and "postgres" in p.name)
    candidates += sorted(
        p
        for p in gen.iterdir()
        if p.is_dir() and "dialect" in p.name and "postgres" not in p.name and p.name != "dialect-core"
    )
    for base in candidates:
        path, module_name = _module_path(base)
        if path is None:
            continue
        existing = sys.modules.get(module_name)
        if existing is not None and getattr(existing, "__file__", None) and Path(
            existing.__file__
        ).resolve() == path.resolve():
            module = existing
        else:
            module = load_module(str(path), module_name)
        d = _dialect_from_module(module)
        if d is not None:
            return d
    raise AssertionError("no postgres dialect found under gen/")


def _metadata():
    return {
        "dmt_schema_version": 1,
        "dmt_version": "0.1.0",
        "generated_at": "2026-11-16T10:00:00Z",
        "invocation_id": "test-invocation",
    }


def _entity_columns():
    return [
        {
            "name": "id", "type": "bigint", "nullable": False, "default": None,
            "identity": False, "description": "", "classification": None, "tags": [],
            "accepted_values": None, "meta": {}, "renamed_from": None,
        },
        {
            "name": "qty", "type": "integer", "nullable": True, "default": None,
            "identity": False, "description": "", "classification": None, "tags": [],
            "accepted_values": None, "meta": {}, "renamed_from": None,
        },
    ]


def _catalog_columns():
    return [
        {
            "name": "id", "type": "bigint", "nullable": False, "default": None,
            "identity": False, "description": "", "classification": None, "tags": [],
            "accepted_values": None, "meta": {"physical_type": "BIGINT"}, "renamed_from": None,
        },
        {
            "name": "qty", "type": "integer", "nullable": True, "default": None,
            "identity": False, "description": "", "classification": None, "tags": [],
            "accepted_values": None, "meta": {"physical_type": "INTEGER"}, "renamed_from": None,
        },
    ]


def _entity(physical):
    return {
        "unique_id": "entity.shop.orders", "resource_type": "entity", "package": "shop",
        "name": "orders", "database": None, "schema": "core", "source_name": None,
        "description": "", "subject_area": None, "tags": [], "owner": None, "meta": {},
        "columns": _entity_columns(), "primary_key": None, "unique_keys": [],
        "foreign_keys": [], "checks": [], "indexes": [], "physical": physical,
        "grants": [], "renamed_from": "was_orders",
        "original_file_path": "models/orders.yml",
    }


def _manifest(node):
    return {
        "metadata": _metadata(),
        "project_name": "shop", "target_name": "dev", "adapter_type": "postgres",
        "defaults": {"enforcement": "auto", "strict_constraints": False},
        "nodes": {"entity.shop.orders": node},
    }


def _catalog():
    node = {
        "unique_id": "table.core.was_orders", "resource_type": "table", "package": None,
        "name": "was_orders", "database": None, "schema": "core", "source_name": None,
        "description": "", "subject_area": None, "tags": [], "owner": None, "meta": {},
        "columns": _catalog_columns(), "primary_key": None, "unique_keys": [],
        "foreign_keys": [], "checks": [], "indexes": [], "physical": {},
        "grants": [], "renamed_from": None, "original_file_path": None,
    }
    return {
        "metadata": _metadata(),
        "project_name": None, "target_name": "dev", "adapter_type": "postgres",
        "defaults": {"enforcement": "auto", "strict_constraints": False},
        "nodes": {"table.core.was_orders": node},
    }


Q = '"?'
REL_WAS = Q + "core" + Q + r"\." + Q + "was_orders" + Q
REL_NEW = Q + "core" + Q + r"\." + Q + "orders" + Q


def test_ac_plan_020_rename_then_rebuild_on_new_name():
    mt = _load_dependency("manifest-types")
    dialect = _postgres_dialect()

    manifest = mt.manifest_from_dict(_manifest(_entity({"postgres": {"fillfactor": 70}})))
    previous = mt.manifest_from_dict(_manifest(_entity({})))
    catalog = mt.manifest_from_dict(_catalog())

    p = migration_planner.plan(manifest, catalog, dialect, previous=previous)
    steps = list(field(p, "steps"))
    sqls = [field(s, "sql") for s in steps]

    rename_re = re.compile(
        r"^\s*ALTER TABLE\s+" + REL_WAS + r"\s+RENAME TO\s+" + Q + "orders" + Q + r"\s*;?\s*$",
        re.IGNORECASE,
    )
    rename_positions = [i for i, sql in enumerate(sqls) if rename_re.match(sql)]
    assert len(rename_positions) == 1, sqls
    rename_pos = rename_positions[0]

    rebuild_positions = [
        i for i, s in enumerate(steps)
        if field(s, "phase") == "rebuild" or field(s, "kind") == "rebuild_table"
    ]
    assert rebuild_positions, sqls
    assert all(rename_pos < i for i in rebuild_positions), sqls
    rename_index = field(steps[rename_pos], "index")
    assert all(rename_index < field(steps[i], "index") for i in rebuild_positions)

    rebuild_sqls = [sqls[i] for i in rebuild_positions]

    inserts = [s for s in rebuild_sqls if re.match(r"^\s*INSERT INTO\b", s, re.IGNORECASE)]
    assert inserts, rebuild_sqls
    from_new = re.compile(r"\bFROM\s+" + REL_NEW + r"(?![A-Za-z0-9_])", re.IGNORECASE)
    assert any(from_new.search(s) for s in inserts), inserts

    drop_re = re.compile(r"^\s*DROP TABLE\s+" + REL_NEW + r"\s*;?\s*$", re.IGNORECASE)
    drops = [s for s in rebuild_sqls if re.match(r"^\s*DROP TABLE\b", s, re.IGNORECASE)]
    assert drops, rebuild_sqls
    assert any(drop_re.match(s) for s in drops), drops

    for sql in sqls[rename_pos + 1:]:
        assert "was_orders" not in sql, sql