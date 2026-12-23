# hotdocs-criterion: sha256:aade211316ed2b7ab061645596d521100bcbafd0fb3486ad4380a51dac1824ac
import importlib.util
import os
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


def _candidate_gen_dirs():
    seen = []
    here = Path(migration_planner.__file__).resolve()
    for p in here.parents:
        if p.name == "gen":
            seen.append(p)
    for start in (here.parent, Path(os.getcwd()).resolve(), Path(__file__).resolve().parent):
        for p in [start] + list(start.parents):
            g = p / "gen"
            if g.is_dir():
                seen.append(g)
    out = []
    for g in seen:
        if g not in out:
            out.append(g)
    return out


def _dependency_path(slug):
    module_name = slug.replace("-", "_")
    for g in _candidate_gen_dirs():
        base = g / slug
        flat = base / (module_name + ".py")
        if flat.is_file():
            return flat
        pkg = base / module_name / "__init__.py"
        if pkg.is_file():
            return pkg
    return None


_CACHE = {}


def _dependency(slug, required_attr):
    if slug in _CACHE:
        return _CACHE[slug]
    module_name = slug.replace("-", "_")
    # Prefer the copy migration_planner itself already uses, when exposed.
    for value in vars(migration_planner).values():
        if hasattr(value, "__name__") and hasattr(value, required_attr) and getattr(value, "__file__", None):
            if getattr(value, "__name__", "") == module_name:
                _CACHE[slug] = value
                return value
    path = _dependency_path(slug)
    if path is None:
        existing = sys.modules.get(module_name)
        if existing is not None and hasattr(existing, required_attr):
            _CACHE[slug] = existing
            return existing
        pytest.fail("cannot locate dependency " + slug)
    existing = sys.modules.get(module_name)
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file and os.path.realpath(existing_file) == os.path.realpath(str(path)):
            _CACHE[slug] = existing
            return existing
    module = load_module(str(path), module_name)
    _CACHE[slug] = module
    return module


def _manifest_types():
    return _dependency("manifest-types", "manifest_from_dict")


def _dialect_core():
    return _dependency("dialect-core", "BaseDialect")


def _make_wary():
    base = _dialect_core().BaseDialect

    class Wary(base):
        def add_constraint_warning(self, n, kind, k, m):
            if kind == "check":
                return "unchecked " + field(k, "name")
            return None

    d = Wary()
    try:
        d.name = "wary"
    except Exception:
        pass
    return d


def _column(name, type_text, physical=None):
    meta = {}
    if physical is not None:
        meta["physical_type"] = physical
    return {
        "name": name,
        "type": type_text,
        "nullable": True,
        "default": None,
        "identity": False,
        "description": "",
        "classification": None,
        "tags": [],
        "accepted_values": None,
        "meta": meta,
        "renamed_from": None,
    }


def _node(unique_id, resource_type, package, name, schema, columns,
          checks=None, unique_keys=None, original_file_path=None):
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
        "unique_keys": unique_keys or [],
        "foreign_keys": [],
        "checks": checks or [],
        "indexes": [],
        "physical": {},
        "grants": [],
        "renamed_from": None,
        "original_file_path": original_file_path,
    }


def _manifest(nodes, project_name):
    mt = _manifest_types()
    return mt.manifest_from_dict({
        "metadata": mt.new_metadata(),
        "project_name": project_name,
        "target_name": "dev",
        "adapter_type": "duckdb",
        "defaults": {"enforcement": "auto", "strict_constraints": False},
        "nodes": {n["unique_id"]: n for n in nodes},
    })


def _check(name, expression):
    return {"name": name, "expression": expression, "enforcement": "auto"}


def _desired_manifest():
    t = _node(
        "entity.shop.t", "entity", "shop", "t", "core",
        [_column("amount", "bigint")],
        checks=[_check("ck_t_amount", "amount >= 0")],
        unique_keys=[{"name": "uq_t", "columns": ["amount"], "enforcement": "auto"}],
        original_file_path="models/t.yml",
    )
    u = _node(
        "entity.shop.u", "entity", "shop", "u", "core",
        [_column("n", "bigint")],
        checks=[_check("ck_u_n", "n > 0")],
        original_file_path="models/u.yml",
    )
    return _manifest([t, u], "shop")


def _catalog(checks=None):
    t = _node(
        "table.core.t", "table", None, "t", "core",
        [_column("amount", "bigint", physical="BIGINT")],
        checks=checks,
    )
    return _manifest([t], None)


def _previous_manifest():
    t = _node(
        "entity.shop.t", "entity", "shop", "t", "core",
        [_column("amount", "bigint")],
        checks=[_check("ck_t_amount", "amount > 0")],
        original_file_path="models/t.yml",
    )
    return _manifest([t], "shop")


def _warnings(p):
    return list(field(p, "warnings"))


def test_ac_plan_016_add_constraint_warning_on_existing_table_only():
    p = migration_planner.plan(_desired_manifest(), _catalog(), _make_wary())
    warnings = _warnings(p)
    assert warnings.count("unchecked ck_t_amount") == 1, warnings
    for w in warnings:
        assert "ck_u_n" not in w, warnings
        assert "uq_t" not in w, warnings


def test_ac_plan_016_changed_check_dropped_then_added_with_one_warning():
    catalog = _catalog(checks=[_check("ck_t_amount", "amount > 0")])
    p = migration_planner.plan(
        _desired_manifest(), catalog, _make_wary(), previous=_previous_manifest()
    )
    steps = list(field(p, "steps"))
    ck_kinds = []
    for s in steps:
        reasons = field(s, "reasons") or []
        if any(field(r, "constraint") == "ck_t_amount" for r in reasons):
            ck_kinds.append(field(s, "kind"))
    assert ck_kinds == ["drop_constraint", "add_constraint"], ck_kinds
    warnings = _warnings(p)
    assert warnings.count("unchecked ck_t_amount") == 1, warnings