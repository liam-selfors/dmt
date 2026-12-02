# hotdocs-criterion: sha256:294d30a9807ec9158ae6fe76244d50fc0e13395fb82829ca1435151039258bfe
import copy
import dataclasses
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


def _candidate_gen_dirs():
    starts = []
    try:
        starts.append(Path(diff_engine.__file__).resolve())
    except Exception:
        pass
    starts.append(Path(__file__).resolve())
    starts.append(Path.cwd().resolve())
    seen = []
    for start in starts:
        for p in [start] + list(start.parents):
            if p.name == "gen" and p not in seen:
                seen.append(p)
            g = p / "gen"
            if g.is_dir() and g not in seen:
                seen.append(g)
    return seen


def _load_dep(slug):
    module_name = slug.replace("-", "_")
    path = None
    for gen in _candidate_gen_dirs():
        base = gen / slug
        flat = base / (module_name + ".py")
        pkg = base / module_name / "__init__.py"
        if flat.is_file():
            path = flat
            break
        if pkg.is_file():
            path = pkg
            break
    assert path is not None, "dependency not found: " + slug
    existing = sys.modules.get(module_name)
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file and Path(existing_file).resolve() == path.resolve():
            return existing
    return load_module(str(path), module_name)


ENTITY_ID = "entity.shop.t"
TABLE_ID = "table.core.t"


def _metadata():
    return {
        "dmt_schema_version": 1,
        "dmt_version": "0.1.0",
        "generated_at": "2026-11-16T10:00:00Z",
        "invocation_id": "test",
    }


def _check(name, expression):
    return {"name": name, "expression": expression, "enforcement": "auto"}


def _column(meta=None):
    return {
        "name": "amount", "type": "integer", "nullable": True, "default": None,
        "identity": False, "description": "", "classification": None, "tags": [],
        "accepted_values": None, "meta": meta or {}, "renamed_from": None,
    }


def _node(unique_id, resource_type, package, checks, original_file_path, meta=None):
    return {
        "unique_id": unique_id, "resource_type": resource_type, "package": package,
        "name": "t", "database": None, "schema": "core", "source_name": None,
        "description": "", "subject_area": None, "tags": [], "owner": None, "meta": {},
        "columns": [_column(meta)], "primary_key": None, "unique_keys": [],
        "foreign_keys": [], "checks": checks, "indexes": [], "physical": {},
        "grants": [], "renamed_from": None, "original_file_path": original_file_path,
    }


def _project_manifest(mt, checks):
    return mt.manifest_from_dict({
        "metadata": _metadata(),
        "project_name": "shop",
        "target_name": "dev",
        "adapter_type": "duckdb",
        "defaults": {"enforcement": "auto", "strict_constraints": False},
        "nodes": {ENTITY_ID: _node(ENTITY_ID, "entity", "shop", checks, "models/t.yml")},
    })


def _catalog(mt, checks):
    return mt.manifest_from_dict({
        "metadata": _metadata(),
        "project_name": None,
        "target_name": "dev",
        "adapter_type": "duckdb",
        "defaults": {"enforcement": "auto", "strict_constraints": False},
        "nodes": {TABLE_ID: _node(TABLE_ID, "table", None, checks, None,
                                  meta={"physical_type": "INTEGER"})},
    })


def _dialect(dc, constraint_names):
    d = dc.BaseDialect(quoting=False)
    caps = d.capabilities
    if dataclasses.is_dataclass(caps) and not isinstance(caps, type):
        new_caps = dataclasses.replace(caps, constraint_names=constraint_names)
    else:
        new_caps = copy.deepcopy(caps)
        if isinstance(new_caps, dict):
            new_caps["constraint_names"] = constraint_names
        else:
            setattr(new_caps, "constraint_names", constraint_names)
    d.capabilities = new_caps
    return d


def _check_changes(change_set):
    out = []
    for ch in field(change_set, "changes"):
        kind = field(ch, "kind")
        if kind not in ("add_constraint", "drop_constraint"):
            continue
        ckind = field(ch, "constraint_kind")
        detail = field(ch, "detail") or {}
        name = field(ch, "constraint")
        if ckind == "check" or "expression" in detail or name in ("ck_t_1", "t_amount_check"):
            out.append((kind, name))
    return out


def test_ac_diff_007_check_matching_by_name_and_by_expression():
    mt = _load_dep("manifest-types")
    dc = _load_dep("dialect-core")
    modes = {ENTITY_ID: {"ck_t_1": "native"}}

    # Case 1: constraint_names true; same name, non-equivalent expression.
    d1 = _dialect(dc, True)
    desired1 = _project_manifest(mt, [_check("ck_t_1", "amount >= 0")])
    previous1 = _project_manifest(mt, [_check("ck_t_1", "amount > 0")])
    catalog1 = _catalog(mt, [_check("ck_t_1", "(amount > 0)")])
    cs1 = diff_engine.diff(desired1, catalog1, d1, modes, previous=previous1, repo_root=None)
    assert _check_changes(cs1) == [
        ("drop_constraint", "ck_t_1"),
        ("add_constraint", "ck_t_1"),
    ]

    # Case 2: constraint_names false; platform-named check with equivalent expression.
    d2 = _dialect(dc, False)
    desired2 = _project_manifest(mt, [_check("ck_t_1", "amount >= 0")])
    catalog2 = _catalog(mt, [_check("t_amount_check", "(amount >= 0)")])
    cs2 = diff_engine.diff(desired2, catalog2, d2, modes, previous=None, repo_root=None)
    assert _check_changes(cs2) == []