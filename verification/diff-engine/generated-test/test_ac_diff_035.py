# hotdocs-criterion: sha256:6ed15acb0cb5d360076bd2c1569c4754e70df4c4f0681ff470cb10b5ac809a79
"""AC-DIFF-035: a check matched by name whose desired expression equals the
catalog's printed form produces no change; a different expression produces
drop_constraint followed by add_constraint."""

import dataclasses
import importlib.util
import os
import sys
from pathlib import Path

import diff_engine


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def _candidate_gen_dirs():
    starts = []
    try:
        starts.append(Path(diff_engine.__file__).resolve())
    except Exception:
        pass
    starts.append(Path(__file__).resolve())
    starts.append(Path(os.getcwd()).resolve())
    seen = []
    for start in starts:
        for p in [start] + list(start.parents):
            if p.name == "gen" and p not in seen:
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
            return flat, module_name
        pkg = base / module_name / "__init__.py"
        if pkg.is_file():
            return pkg, module_name
    raise FileNotFoundError("cannot locate dependency " + repr(slug))


def _load_dep(slug):
    module_name = slug.replace("-", "_")
    existing = sys.modules.get(module_name)
    if existing is not None and getattr(existing, "__file__", None):
        return existing
    path, module_name = _dep_path(slug)
    return load_module(str(path), module_name)


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _deps():
    return _load_dep("manifest-types"), _load_dep("dialect-core")


def _make_pg(dialect_core):
    caps = dataclasses.replace(
        dialect_core.BaseDialect.capabilities,
        dialect="postgres",
        constraint_names=True,
    )

    class Pg(dialect_core.BaseDialect):
        name = "postgres"
        variant = None
        capabilities = caps

    return Pg()


def _manifest(mt, nodes, project_name):
    return mt.Manifest(
        metadata=mt.new_metadata(),
        project_name=project_name,
        target_name="dev",
        adapter_type="postgres",
        defaults={"enforcement": "auto", "strict_constraints": False},
        nodes=nodes,
    )


def _node(mt, unique_id, resource_type, package, check_expression, path):
    return mt.Node(
        unique_id=unique_id,
        resource_type=resource_type,
        package=package,
        name="t",
        database=None,
        schema="core",
        source_name=None,
        description="",
        subject_area=None,
        tags=[],
        owner=None,
        meta={},
        columns=[mt.Column(name="k", type="string(5)")],
        primary_key=None,
        unique_keys=[],
        foreign_keys=[],
        checks=[mt.Check(name="ck_k", expression=check_expression)],
        indexes=[],
        physical={},
        grants=[],
        renamed_from=None,
        original_file_path=path,
    )


def _entity(mt, check_expression):
    node = _node(mt, "entity.shop.t", "entity", "shop", check_expression, "models/t.yml")
    return _manifest(mt, {"entity.shop.t": node}, "shop")


def _catalog(mt):
    node = _node(mt, "table.core.t", "table", None, "((k)::text = 'a'::text)", None)
    return _manifest(mt, {"table.core.t": node}, None)


MODES = {"entity.shop.t": {"ck_k": "native"}}


def test_ac_diff_035_catalog_printed_check_no_change_then_reworded_drop_add():
    mt, dialect_core = _deps()
    dialect = _make_pg(dialect_core)
    catalog = _catalog(mt)
    previous = _entity(mt, "k = 'a'")

    # Desired equals the catalog's printed expression: no change.
    desired = _entity(mt, "((k)::text = 'a'::text)")
    result = diff_engine.diff(desired, catalog, dialect, MODES, previous=previous)
    changes = list(field(result, "changes"))
    assert changes == [], [
        (field(c, "kind"), field(c, "constraint")) for c in changes
    ]

    # Desired differs from both previous and catalog: drop then add.
    desired = _entity(mt, "k = 'b'")
    result = diff_engine.diff(desired, catalog, dialect, MODES, previous=previous)
    changes = list(field(result, "changes"))
    ck_changes = [c for c in changes if field(c, "constraint") == "ck_k"]
    kinds = [field(c, "kind") for c in ck_changes]
    assert kinds == ["drop_constraint", "add_constraint"], kinds
    for c in ck_changes:
        assert field(c, "constraint_kind") == "check"
        assert field(c, "relation_key") == "core.t"
        assert field(c, "unique_id") == "entity.shop.t"