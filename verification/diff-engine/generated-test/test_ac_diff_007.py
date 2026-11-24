# hotdocs-criterion: sha256:bcd3304c8d4d1f44643fc13c7673efd04db42932852e720140834e9f03745cb0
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
    out = []
    here = getattr(diff_engine, "__file__", None)
    if here:
        for p in Path(here).resolve().parents:
            if p.name == "gen":
                out.append(p)
                break
    out.append(Path(os.getcwd()).resolve() / "gen")
    out.append(Path(__file__).resolve().parent.parent.parent / "gen")
    return out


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
    raise AssertionError("dependency not found: " + slug)


def _load_dep(slug):
    module_name = slug.replace("-", "_")
    path = _dep_path(slug)
    existing = sys.modules.get(module_name)
    if existing is not None and getattr(existing, "__file__", None):
        if os.path.realpath(existing.__file__) == os.path.realpath(str(path)):
            return existing
    return load_module(str(path), module_name)


METADATA = {
    "dmt_schema_version": 1,
    "dmt_version": "0.1.0",
    "generated_at": "2026-11-16T10:00:00Z",
    "invocation_id": "00000000-0000-0000-0000-000000000000",
}


def _check(name, expression):
    return {"name": name, "expression": expression, "enforcement": "auto"}


def _column(meta):
    return {
        "name": "amount", "type": "decimal(10,2)", "nullable": True,
        "default": None, "identity": False, "description": "",
        "classification": None, "tags": [], "accepted_values": None,
        "meta": meta, "renamed_from": None,
    }


def _node(unique_id, resource_type, package, checks, path, meta):
    return {
        "unique_id": unique_id, "resource_type": resource_type,
        "package": package, "name": "t", "database": None, "schema": "core",
        "source_name": None, "description": "", "subject_area": None,
        "tags": [], "owner": None, "meta": {},
        "columns": [_column(meta)], "primary_key": None, "unique_keys": [],
        "foreign_keys": [], "checks": checks, "indexes": [], "physical": {},
        "grants": [], "renamed_from": None, "original_file_path": path,
    }


def _manifest(mt, checks):
    return mt.manifest_from_dict({
        "metadata": dict(METADATA),
        "project_name": "shop", "target_name": "dev", "adapter_type": "duckdb",
        "defaults": {"enforcement": "auto", "strict_constraints": False},
        "nodes": {"entity.shop.t": _node(
            "entity.shop.t", "entity", "shop", checks, "models/t.yml", {})},
    })


def _catalog(mt, checks):
    return mt.manifest_from_dict({
        "metadata": dict(METADATA),
        "project_name": None, "target_name": "dev", "adapter_type": "duckdb",
        "defaults": {"enforcement": "auto", "strict_constraints": False},
        "nodes": {"table.core.t": _node(
            "table.core.t", "table", None, checks, None,
            {"physical_type": "DECIMAL(10,2)"})},
    })


def _dialect(dc, constraint_names):
    d = dc.BaseDialect()
    caps = dataclasses.replace(d.capabilities, constraint_names=constraint_names)
    try:
        d.capabilities = caps
    except AttributeError:
        cls = type("PatchedDialect", (type(d),), {"capabilities": caps})
        d = cls()
    assert d.capabilities.constraint_names is constraint_names
    return d


def _check_changes(cs):
    return [
        c for c in field(cs, "changes")
        if field(c, "kind") in ("add_constraint", "drop_constraint")
    ]


MODES = {"entity.shop.t": {"ck_t_1": "native"}}


def test_check_matched_by_name_with_changed_expression_drops_then_adds():
    mt = _load_dep("manifest-types")
    dc = _load_dep("dialect-core")
    manifest = _manifest(mt, [_check("ck_t_1", "amount >= 0")])
    previous = _manifest(mt, [_check("ck_t_1", "amount > 0")])
    catalog = _catalog(mt, [_check("ck_t_1", "(amount > 0)")])

    cs = diff_engine.diff(manifest, catalog, _dialect(dc, True), MODES, previous=previous)
    changes = _check_changes(cs)

    assert [field(c, "kind") for c in changes] == ["drop_constraint", "add_constraint"]
    drop, add = changes
    assert field(drop, "detail").get("name") == "ck_t_1"
    assert field(add, "constraint") == "ck_t_1"


def test_check_matched_by_normalized_expression_without_constraint_names():
    mt = _load_dep("manifest-types")
    dc = _load_dep("dialect-core")
    manifest = _manifest(mt, [_check("ck_t_1", "amount >= 0")])
    catalog = _catalog(mt, [_check("t_amount_check", "(amount >= 0)")])

    cs = diff_engine.diff(manifest, catalog, _dialect(dc, False), MODES)
    changes = _check_changes(cs)

    assert changes == []