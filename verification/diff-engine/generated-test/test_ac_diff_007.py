# hotdocs-criterion: sha256:e63a2da6f8aa703cab97e40ff63e7c422c4eb4a76e4b2fa573bf33bff59f7d9d
"""AC-DIFF-007: checks matched by name (constraint_names true) vs by
equivalent expression (constraint_names false)."""

import copy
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


def _gen_candidates():
    seen = []
    starts = []
    try:
        starts.append(Path(diff_engine.__file__).resolve())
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


def _load_dep(slug):
    module_name = slug.replace("-", "_")
    for gen in _gen_candidates():
        base = gen / slug
        flat = base / (module_name + ".py")
        pkg = base / module_name / "__init__.py"
        if flat.is_file():
            path = flat
        elif pkg.is_file():
            path = pkg
        else:
            continue
        existing = sys.modules.get(module_name)
        if existing is not None:
            f = getattr(existing, "__file__", None)
            if f and Path(f).resolve() == path.resolve():
                return existing
        return load_module(str(path), module_name)
    raise RuntimeError("dependency not found: " + slug)


METADATA = {
    "dmt_schema_version": 1,
    "dmt_version": "0.1.0a1",
    "generated_at": "2026-11-16T10:00:00Z",
    "invocation_id": "test-invocation",
}


def _column(name, type_text, physical=None):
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
        "meta": {"physical_type": physical} if physical else {},
        "renamed_from": None,
    }


def _node(unique_id, resource_type, package, checks, physical_col=None):
    return {
        "unique_id": unique_id,
        "resource_type": resource_type,
        "package": package,
        "name": "t",
        "database": None,
        "schema": "core",
        "source_name": None,
        "description": "",
        "subject_area": None,
        "tags": [],
        "owner": None,
        "meta": {},
        "columns": [_column("amount", "integer", physical_col)],
        "primary_key": None,
        "unique_keys": [],
        "foreign_keys": [],
        "checks": [
            {"name": n, "expression": e, "enforcement": "auto"} for n, e in checks
        ],
        "indexes": [],
        "physical": {},
        "grants": [],
        "renamed_from": None,
        "original_file_path": "models/t.yml" if resource_type == "entity" else None,
    }


def _manifest(mt, nodes, project_name):
    return mt.manifest_from_dict(
        {
            "metadata": dict(METADATA),
            "project_name": project_name,
            "target_name": "dev",
            "adapter_type": "duckdb",
            "defaults": {"enforcement": "auto", "strict_constraints": False},
            "nodes": {n["unique_id"]: n for n in nodes},
        }
    )


def _entity_manifest(mt, checks):
    return _manifest(mt, [_node("entity.shop.t", "entity", "shop", checks)], "shop")


def _catalog(mt, checks):
    return _manifest(
        mt,
        [_node("table.core.t", "table", None, checks, physical_col="INTEGER")],
        None,
    )


def _dialect(dc, constraint_names):
    base = dc.BaseDialect(quoting=False)
    caps = copy.deepcopy(base.capabilities)
    caps.constraint_names = constraint_names

    class _D(dc.BaseDialect):
        pass

    _D.capabilities = caps
    d = _D(quoting=False)
    try:
        d.capabilities = caps
    except Exception:
        pass
    assert field(d.capabilities, "constraint_names") is constraint_names
    return d


def _check_changes(changeset):
    out = []
    for c in field(changeset, "changes"):
        kind = field(c, "kind")
        if kind not in ("add_constraint", "drop_constraint"):
            continue
        ck = field(c, "constraint_kind")
        name = field(c, "constraint")
        if ck == "check" or (ck is None and name in ("ck_t_1", "t_amount_check")):
            out.append(c)
    return out


def test_ac_diff_007_check_changed_by_name_and_equivalent_by_expression():
    mt = _load_dep("manifest-types")
    dc = _load_dep("dialect-core")
    modes = {"entity.shop.t": {"ck_t_1": "native"}}

    # First: constraint_names true, matched by name, expression changed.
    first = diff_engine.diff(
        _entity_manifest(mt, [("ck_t_1", "amount >= 0")]),
        _catalog(mt, [("ck_t_1", "(amount > 0)")]),
        _dialect(dc, True),
        modes,
        previous=_entity_manifest(mt, [("ck_t_1", "amount > 0")]),
    )
    first_checks = _check_changes(first)
    assert [(field(c, "kind"), field(c, "constraint")) for c in first_checks] == [
        ("drop_constraint", "ck_t_1"),
        ("add_constraint", "ck_t_1"),
    ]

    # Second: constraint_names false, catalog check has a generated name but an
    # equivalent expression -> no check changes.
    second = diff_engine.diff(
        _entity_manifest(mt, [("ck_t_1", "amount >= 0")]),
        _catalog(mt, [("t_amount_check", "(amount >= 0)")]),
        _dialect(dc, False),
        modes,
    )
    assert _check_changes(second) == []