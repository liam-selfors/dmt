# hotdocs-criterion: sha256:9d78afb46470e7c545273bd5addc975792b61b4d6593133bba274ad45015a1bb
"""AC-PLAN-016: add_constraint_warning is consulted for add_constraint changes
on entities the catalog already holds, and its messages are added to the
plan's warnings once per change."""

import importlib.util
import os
import sys
from pathlib import Path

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
    starts = []
    try:
        starts.append(Path(migration_planner.__file__).resolve())
    except Exception:
        pass
    starts.append(Path(__file__).resolve())
    starts.append(Path.cwd().resolve())
    for start in starts:
        for p in [start] + list(start.parents):
            if p.name == "gen" and p.is_dir() and p not in seen:
                seen.append(p)
            g = p / "gen"
            if g.is_dir() and g not in seen:
                seen.append(g)
    return seen


def _dep_path(slug):
    module_name = slug.replace("-", "_")
    for gen in _candidate_gen_dirs():
        base = gen / slug
        flat = base / (module_name + ".py")
        if flat.is_file():
            return flat
        pkg = base / module_name / "__init__.py"
        if pkg.is_file():
            return pkg
    raise AssertionError("cannot locate dependency " + slug)


def _load_dep(slug, required_attr):
    module_name = slug.replace("-", "_")
    existing = sys.modules.get(module_name)
    if existing is not None and hasattr(existing, required_attr):
        return existing
    path = _dep_path(slug)
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file and os.path.realpath(existing_file) == os.path.realpath(str(path)):
            return existing
    return load_module(str(path), module_name)


def _deps():
    mt = _load_dep("manifest-types", "manifest_from_dict")
    dc = _load_dep("dialect-core", "BaseDialect")
    return mt, dc


def _make_wary(dc):
    class Wary(dc.BaseDialect):
        name = "wary"

        def add_constraint_warning(self, n, kind, k, m):
            if kind == "check":
                return "unchecked " + field(k, "name")
            return None

    return Wary()


def _column(name, physical=None):
    return {
        "name": name, "type": "bigint", "nullable": True, "default": None,
        "identity": False, "description": "", "classification": None,
        "tags": [], "accepted_values": None,
        "meta": ({"physical_type": physical} if physical else {}),
        "renamed_from": None,
    }


def _node(unique_id, resource_type, package, name, columns, unique_keys=None,
          checks=None, original_file_path=None):
    return {
        "unique_id": unique_id, "resource_type": resource_type,
        "package": package, "name": name, "database": None, "schema": "core",
        "source_name": None, "description": "", "subject_area": None,
        "tags": [], "owner": None, "meta": {}, "columns": columns,
        "primary_key": None, "unique_keys": unique_keys or [],
        "foreign_keys": [], "checks": checks or [], "indexes": [],
        "physical": {}, "grants": [], "renamed_from": None,
        "original_file_path": original_file_path,
    }


def _check(name, expression):
    return {"name": name, "expression": expression, "enforcement": "auto"}


def _manifest(mt, nodes, project_name="shop"):
    return mt.manifest_from_dict({
        "metadata": mt.new_metadata(),
        "project_name": project_name,
        "target_name": "dev",
        "adapter_type": "duckdb",
        "defaults": {"enforcement": "auto", "strict_constraints": False},
        "nodes": {n["unique_id"]: n for n in nodes},
    })


def _desired(mt):
    t = _node(
        "entity.shop.t", "entity", "shop", "t", [_column("amount")],
        unique_keys=[{"name": "uq_t", "columns": ["amount"], "enforcement": "auto"}],
        checks=[_check("ck_t_amount", "amount >= 0")],
        original_file_path="models/t.yml",
    )
    u = _node(
        "entity.shop.u", "entity", "shop", "u", [_column("n")],
        checks=[_check("ck_u_n", "n > 0")],
        original_file_path="models/u.yml",
    )
    return _manifest(mt, [t, u])


def _catalog(mt, checks):
    t = _node(
        "table.core.t", "table", None, "t", [_column("amount", "BIGINT")],
        checks=checks,
    )
    return _manifest(mt, [t], project_name=None)


def _previous(mt):
    t = _node(
        "entity.shop.t", "entity", "shop", "t", [_column("amount")],
        checks=[_check("ck_t_amount", "amount > 0")],
        original_file_path="models/t.yml",
    )
    return _manifest(mt, [t])


def _warnings(p):
    return [str(w) for w in (field(p, "warnings") or [])]


def test_add_constraint_warning_for_existing_table_only():
    mt, dc = _deps()
    p = migration_planner.plan(_desired(mt), _catalog(mt, []), _make_wary(dc))
    warnings = _warnings(p)
    assert warnings.count("unchecked ck_t_amount") == 1, warnings
    for w in warnings:
        assert "ck_u_n" not in w, warnings
        assert "uq_t" not in w, warnings


def test_changed_check_drop_then_add_with_one_warning():
    mt, dc = _deps()
    catalog = _catalog(mt, [_check("ck_t_amount", "amount > 0")])
    p = migration_planner.plan(
        _desired(mt), catalog, _make_wary(dc), previous=_previous(mt)
    )

    ck_steps = []
    for step in field(p, "steps"):
        reasons = field(step, "reasons") or []
        if any(field(r, "constraint") == "ck_t_amount" for r in reasons):
            ck_steps.append(step)
    kinds = [field(s, "kind") for s in ck_steps]
    assert kinds == ["drop_constraint", "add_constraint"], kinds

    warnings = _warnings(p)
    assert warnings.count("unchecked ck_t_amount") == 1, warnings