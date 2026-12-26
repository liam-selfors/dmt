# hotdocs-criterion: sha256:04a7563ce9fb09eaa1d73ca7ac41e6337a541ac06cfafc8a4b8b7b81ac8cfc62
import importlib.util
import inspect
import os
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


def _gen_dirs():
    dirs = []
    try:
        here = Path(migration_planner.__file__).resolve()
        for p in here.parents:
            if p.name == "gen":
                dirs.append(p)
                break
    except Exception:
        pass
    for start in (Path(os.getcwd()).resolve(), Path(__file__).resolve()):
        for p in [start] + list(start.parents):
            cand = p / "gen"
            if cand.is_dir() and cand not in dirs:
                dirs.append(cand)
    return dirs


def _dep_path(slug):
    module_name = slug.replace("-", "_")
    for gen in _gen_dirs():
        base = gen / slug
        flat = base / (module_name + ".py")
        if flat.is_file():
            return flat
        pkg = base / module_name / "__init__.py"
        if pkg.is_file():
            return pkg
    raise AssertionError("dependency not found: " + slug)


def _load_dep(slug):
    module_name = slug.replace("-", "_")
    path = _dep_path(slug)
    existing = sys.modules.get(module_name)
    if existing is not None and getattr(existing, "__file__", None):
        try:
            if Path(existing.__file__).resolve() == path.resolve():
                return existing
        except OSError:
            pass
    return load_module(str(path), module_name)


def _pg(dialect_postgres):
    candidates = []
    for attr_name in dir(dialect_postgres):
        obj = getattr(dialect_postgres, attr_name)
        if inspect.isclass(obj) and getattr(obj, "__module__", None) == dialect_postgres.__name__:
            candidates.append(obj)
    candidates.sort(key=lambda c: (not c.__name__.lower().endswith("dialect"), c.__name__))
    for cls in candidates:
        for kwargs in ({}, {"quoting": False}):
            try:
                inst = cls(**kwargs)
            except Exception:
                continue
            if getattr(inst, "name", None) == "postgres" and hasattr(inst, "create_index"):
                return inst
    for attr_name in ("dialect", "get_dialect", "make_dialect", "create_dialect"):
        fn = getattr(dialect_postgres, attr_name, None)
        if callable(fn):
            try:
                inst = fn()
            except Exception:
                continue
            if getattr(inst, "name", None) == "postgres":
                return inst
    raise AssertionError("could not construct the postgres dialect")


def _column(name, type_, nullable):
    return {"name": name, "type": type_, "nullable": nullable, "default": None,
            "identity": False, "description": "", "classification": None, "tags": [],
            "accepted_values": None, "meta": {}, "renamed_from": None}


def _node():
    return {
        "unique_id": "entity.shop.t", "resource_type": "entity", "package": "shop",
        "name": "t", "database": None, "schema": "core", "source_name": None,
        "description": "", "subject_area": None, "tags": [], "owner": None, "meta": {},
        "columns": [_column("id", "bigint", False), _column("label", "string", True)],
        "primary_key": {"name": "pk_t", "columns": ["id"], "enforcement": "auto"},
        "unique_keys": [], "foreign_keys": [], "checks": [],
        "indexes": [{"name": "ix_l", "columns": ["label"], "unique": False,
                     "postgres": {"method": "gin", "opclass": ["gin_trgm_ops"]}}],
        "physical": {}, "grants": [], "renamed_from": None,
        "original_file_path": "models/t.yml",
    }


def _manifest(mt, extensions=None):
    d = {
        "metadata": mt.new_metadata(),
        "project_name": "shop", "target_name": "dev", "adapter_type": "postgres",
        "defaults": {"enforcement": "auto", "strict_constraints": False},
        "nodes": {"entity.shop.t": _node()},
    }
    if extensions is not None:
        d["platform"] = {"postgres": {"extensions": extensions}}
    return mt.manifest_from_dict(d)


def _catalog(mt, opclasses, with_platform=True):
    d = {
        "metadata": mt.new_metadata(),
        "project_name": None, "target_name": "dev", "adapter_type": "postgres",
        "defaults": {"enforcement": "auto", "strict_constraints": False},
        "nodes": {},
    }
    if with_platform:
        d["platform"] = {"postgres": {"extensions": [], "opclasses": opclasses}}
    return mt.manifest_from_dict(d)


def _opc(schema, visible):
    return {"name": "gin_trgm_ops", "schema": schema, "method": "gin", "is_visible": visible}


def _index_sql(p):
    out = []
    for s in field(p, "steps"):
        sql = field(s, "sql") or ""
        if "INDEX" in sql.upper():
            out.append(sql)
    if not out:
        out = [field(s, "sql") or "" for s in field(p, "steps")]
    return "\n".join(out)


def test_ac_plan_037_opclass_resolution():
    mt = _load_dep("manifest-types")
    dp = _load_dep("dialect-postgres")

    # One opclass, only in schema ext, not visible -> qualified
    p = migration_planner.plan(_manifest(mt), _catalog(mt, [_opc("ext", False)]), _pg(dp))
    assert "ext.gin_trgm_ops" in _index_sql(p)

    # Visible -> bare
    p = migration_planner.plan(_manifest(mt), _catalog(mt, [_opc("ext", True)]), _pg(dp))
    assert "(label gin_trgm_ops)" in _index_sql(p)

    # Several, none visible -> PlanError naming both
    with pytest.raises(migration_planner.PlanError) as ei:
        migration_planner.plan(
            _manifest(mt), _catalog(mt, [_opc("a", False), _opc("b", False)]), _pg(dp))
    msg = str(ei.value)
    assert "a.gin_trgm_ops" in msg
    assert "b.gin_trgm_ops" in msg

    # None found, pg_trgm declared in schema ext and not installed -> qualified
    p = migration_planner.plan(
        _manifest(mt, extensions=[{"name": "pg_trgm", "schema": "ext"}]),
        _catalog(mt, []), _pg(dp))
    assert "ext.gin_trgm_ops" in _index_sql(p)

    # None found, nothing declared -> PlanError "was not found"
    with pytest.raises(migration_planner.PlanError) as ei:
        migration_planner.plan(_manifest(mt), _catalog(mt, []), _pg(dp))
    assert "was not found" in str(ei.value)

    # Offline catalog (platform None) -> left as written
    p = migration_planner.plan(_manifest(mt), _catalog(mt, [], with_platform=False), _pg(dp))
    assert "(label gin_trgm_ops)" in _index_sql(p)