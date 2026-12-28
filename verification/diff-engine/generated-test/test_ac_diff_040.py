# hotdocs-criterion: sha256:ae31986ba0630cd20cf3891ab97e2177173d9bdcad8234afd114d14228b3b421
import importlib.util
import os
import sys
from pathlib import Path

import pytest

import diff_engine


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def _candidate_gen_dirs():
    dirs = []
    try:
        here = Path(diff_engine.__file__).resolve()
        for p in here.parents:
            if p.name == "gen":
                dirs.append(p)
            if (p / "gen").is_dir():
                dirs.append(p / "gen")
    except Exception:
        pass
    try:
        for p in [Path(__file__).resolve()] + list(Path(__file__).resolve().parents):
            if p.name == "gen":
                dirs.append(p)
            if (p / "gen").is_dir():
                dirs.append(p / "gen")
    except Exception:
        pass
    cwd_gen = Path.cwd() / "gen"
    if cwd_gen.is_dir():
        dirs.append(cwd_gen)
    seen = []
    for d in dirs:
        if d not in seen:
            seen.append(d)
    return seen


def load_dependency(slug):
    module_name = slug.replace("-", "_")
    existing = sys.modules.get(module_name)
    if existing is not None and getattr(existing, "__file__", None):
        return existing
    for gen in _candidate_gen_dirs():
        base = gen / slug
        flat = base / (module_name + ".py")
        pkg = base / module_name / "__init__.py"
        path = flat if flat.is_file() else pkg
        if path.is_file():
            existing = sys.modules.get(module_name)
            if existing is not None:
                existing_file = getattr(existing, "__file__", None)
                if existing_file and os.path.realpath(existing_file) == os.path.realpath(str(path)):
                    return existing
            return load_module(str(path), module_name)
    pytest.fail("cannot locate dependency " + slug)


def deps():
    return load_dependency("manifest-types"), load_dependency("dialect-core")


def column_dict(name, type_):
    return {
        "name": name, "type": type_, "nullable": True, "default": None,
        "identity": False, "description": "", "classification": None,
        "tags": [], "accepted_values": None, "meta": {}, "renamed_from": None,
    }


def node_dict(unique_id, resource_type, package, check_expression, original_file_path):
    return {
        "unique_id": unique_id, "resource_type": resource_type, "package": package,
        "name": "t", "database": None, "schema": "core", "source_name": None,
        "description": "", "subject_area": None, "tags": [], "owner": None,
        "meta": {}, "columns": [column_dict("k", "integer")],
        "primary_key": None, "unique_keys": [], "foreign_keys": [],
        "checks": [{"name": "ck_k", "expression": check_expression, "enforcement": "auto"}],
        "indexes": [], "physical": {}, "grants": [], "renamed_from": None,
        "original_file_path": original_file_path,
    }


def manifest(mt, project_name, nodes):
    return mt.manifest_from_dict({
        "metadata": mt.new_metadata(),
        "project_name": project_name, "target_name": "dev", "adapter_type": "duckdb",
        "defaults": {"enforcement": "auto", "strict_constraints": False},
        "nodes": {n["unique_id"]: n for n in nodes},
    })


def run_diff(previous_expr, desired_expr):
    mt, dc = deps()
    dialect = dc.BaseDialect()
    assert dialect.capabilities.constraint_names is True
    desired = manifest(mt, "shop", [node_dict("entity.shop.t", "entity", "shop", desired_expr, "models/t.yml")])
    previous = manifest(mt, "shop", [node_dict("entity.shop.t", "entity", "shop", previous_expr, "models/t.yml")])
    catalog = manifest(mt, None, [node_dict("table.core.t", "table", None, previous_expr, None)])
    modes = {"entity.shop.t": {"ck_k": "native"}}
    result = diff_engine.diff(desired, catalog, dialect, modes, previous=previous)
    return list(field(result, "changes"))


def test_reworded_unparseable_check_is_no_change():
    changes = run_diff('"K" !!! 1', "(k  !!!  1)")
    assert changes == []


def test_quotes_inside_string_literal_kept_so_check_is_replaced():
    changes = run_diff("k !!! '\"a\"'", "k !!! 'a'")
    assert [field(c, "kind") for c in changes] == ["drop_constraint", "add_constraint"]
    for c in changes:
        assert field(c, "constraint") == "ck_k"
        assert field(c, "constraint_kind") == "check"


def test_unbalanced_paren_not_stripped_so_check_is_replaced():
    changes = run_diff("(k !!! 1x", "k !!! 1")
    assert [field(c, "kind") for c in changes] == ["drop_constraint", "add_constraint"]
    for c in changes:
        assert field(c, "constraint") == "ck_k"
        assert field(c, "constraint_kind") == "check"