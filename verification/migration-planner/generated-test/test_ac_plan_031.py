# hotdocs-criterion: sha256:810f7d4a46fe36f7c16834a9374d29ebaecd4f5563af6fabec679a5818993258
import importlib.util
import json
import sys
from pathlib import Path

import pytest

import migration_planner


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def _gen_dir():
    return next(p for p in Path(migration_planner.__file__).resolve().parents if p.name == "gen")


def _load_dep(slug):
    module_name = slug.replace("-", "_")
    base = _gen_dir() / slug
    flat = base / (module_name + ".py")
    pkg = base / module_name / "__init__.py"
    path = flat if flat.is_file() else pkg
    existing = sys.modules.get(module_name)
    if existing is not None and getattr(existing, "__file__", None):
        try:
            if Path(existing.__file__).resolve() == path.resolve():
                return existing
        except OSError:
            pass
    return load_module(str(path), module_name)


def _is_dialect(obj):
    return obj is not None and hasattr(obj, "capabilities") and hasattr(obj, "add_column")


def _duckdb_dialect():
    reg = _load_dep("dialect-registry")
    candidates = ["get_dialect", "dialect_for", "load_dialect", "make_dialect", "dialect", "get", "resolve_dialect"]
    for name in candidates:
        fn = getattr(reg, name, None)
        if not callable(fn):
            continue
        for args, kwargs in (
            (("duckdb",), {}),
            (("duckdb",), {"quoting": False}),
            (("duckdb", None), {}),
        ):
            try:
                d = fn(*args, **kwargs)
            except TypeError:
                continue
            except Exception:
                continue
            if isinstance(d, type):
                try:
                    d = d()
                except Exception:
                    continue
            if _is_dialect(d):
                return d
    pytest.fail("could not obtain the duckdb dialect from dialect-registry")


def _column(name, type_, nullable=True, identity=False):
    return {"name": name, "type": type_, "nullable": nullable, "default": None,
            "identity": identity, "description": "", "classification": None, "tags": [],
            "accepted_values": None, "meta": {}, "renamed_from": None}


def _node(unique_id, resource_type, package, columns):
    return {"unique_id": unique_id, "resource_type": resource_type, "package": package,
            "name": "t", "database": None, "schema": "main", "source_name": None,
            "description": "", "subject_area": None, "tags": [], "owner": None, "meta": {},
            "columns": columns,
            "primary_key": {"name": "pk_t", "columns": ["id"], "enforcement": "auto"},
            "unique_keys": [], "foreign_keys": [], "checks": [], "indexes": [],
            "physical": {}, "grants": [], "renamed_from": None,
            "original_file_path": "models/t.yml" if resource_type == "entity" else None}


def _metadata():
    return {"dmt_schema_version": 1, "dmt_version": "0.0.0",
            "generated_at": "2026-11-16T10:00:00Z", "invocation_id": "x"}


def _manifests(seq_nullable):
    mt = _load_dep("manifest-types")
    id_c = _column("id", "bigint", nullable=False)
    name_c = _column("name", "string")
    cat_id = dict(id_c, meta={"physical_type": "BIGINT"})
    cat_name = dict(name_c, meta={"physical_type": "VARCHAR"})
    manifest = {
        "metadata": _metadata(), "project_name": "shop", "target_name": "dev",
        "adapter_type": "duckdb",
        "defaults": {"enforcement": "auto", "strict_constraints": False},
        "nodes": {"entity.shop.t": _node("entity.shop.t", "entity", "shop", [
            id_c, name_c, _column("seq", "bigint", nullable=seq_nullable, identity=True)])},
    }
    catalog = {
        "metadata": _metadata(), "project_name": None, "target_name": "dev",
        "adapter_type": "duckdb",
        "defaults": {"enforcement": "auto", "strict_constraints": False},
        "nodes": {"table.main.t": _node("table.main.t", "table", None, [cat_id, cat_name])},
    }
    return mt.manifest_from_dict(manifest), mt.manifest_from_dict(catalog)


def _run(seq_nullable):
    manifest, catalog = _manifests(seq_nullable)
    p = migration_planner.plan(manifest, catalog, _duckdb_dialect())
    return p, migration_planner.plan_to_dict(p)


def test_identity_not_null_add_column_rebuild_is_safe():
    p, d = _run(seq_nullable=False)
    steps = d["steps"]
    rebuild_steps = [s for s in steps if s["kind"] == "rebuild_table"]
    assert rebuild_steps, json.dumps(steps, default=str)
    for s in rebuild_steps:
        assert s["relation_key"] == "main.t"
        assert s["classification"] == "safe"

    groups = migration_planner.group_steps(field(p, "steps"))
    rebuild_groups = [g for g in groups if field(g, "kind") == "rebuild_table"]
    assert len(rebuild_groups) == 1
    g = rebuild_groups[0]
    assert field(g, "classification") == "safe"
    for s in field(g, "steps"):
        assert field(s, "classification") == "safe"
        assert field(s, "relation_key") == "main.t"

    reason_text = "add_column not supported on duckdb"
    blob = json.dumps(rebuild_steps, default=str)
    assert reason_text in blob

    assert d["has_destructive"] is False
    assert field(p, "has_destructive") is False


def test_identity_nullable_add_column_uses_sequence():
    p, d = _run(seq_nullable=True)
    steps = d["steps"]
    assert not [s for s in steps if s["kind"] == "rebuild_table"]
    add_steps = [s for s in steps if s["kind"] == "add_column"]
    assert add_steps, json.dumps(steps, default=str)
    sqls = [s["sql"] for s in add_steps]
    seq_idx = [i for i, q in enumerate(sqls) if q.strip().upper().startswith("CREATE SEQUENCE")]
    alter_idx = [i for i, q in enumerate(sqls)
                 if "ALTER TABLE" in q.upper() and "ADD COLUMN" in q.upper() and "SEQ" in q.upper()]
    assert len(seq_idx) == 1, sqls
    assert len(alter_idx) == 1, sqls
    assert seq_idx[0] < alter_idx[0]
    assert len(sqls) == 2, sqls
    for s in add_steps:
        assert s["relation_key"] == "main.t"