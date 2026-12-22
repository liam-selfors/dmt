# hotdocs-criterion: sha256:3e59a88d5923109604e777c570c4c96522e94fe551efdfd26e9cbfcaf9116b6a
"""AC-DIFF-007: checks are matched by name when constraint_names is true
(a changed expression gives drop_constraint then add_constraint), and by
equivalent expression otherwise (a platform-named but equivalent check
gives no change)."""

import copy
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


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _dep_path(slug):
    module_name = slug.replace("-", "_")
    candidates = []
    here = Path(diff_engine.__file__).resolve()
    for p in here.parents:
        if p.name == "gen":
            candidates.append(p)
        candidates.append(p / "gen")
    candidates.append(Path.cwd() / "gen")
    for gen in candidates:
        base = gen / slug
        flat = base / (module_name + ".py")
        if flat.is_file():
            return flat
        pkg = base / module_name / "__init__.py"
        if pkg.is_file():
            return pkg
    raise AssertionError("cannot locate dependency " + slug)


def _load_dep(slug):
    module_name = slug.replace("-", "_")
    path = _dep_path(slug)
    existing = sys.modules.get(module_name)
    if existing is not None and getattr(existing, "__file__", None):
        if os.path.realpath(existing.__file__) == os.path.realpath(str(path)):
            return existing
    return load_module(str(path), module_name)


def _deps():
    mt = _load_dep("manifest-types")
    dc = _load_dep("dialect-core")
    return mt, dc


def _dialect(dc, constraint_names):
    d = dc.BaseDialect()
    caps = copy.copy(d.capabilities)
    setattr(caps, "constraint_names", constraint_names)
    d.capabilities = caps
    return d


UID = "entity.shop.t"
CAT_UID = "table.core.t"


def _entity(mt, checks):
    return mt.Node(
        unique_id=UID,
        resource_type="entity",
        package="shop",
        name="t",
        schema="core",
        columns=[mt.Column(name="amount", type="decimal(10,2)", nullable=True)],
        checks=checks,
        original_file_path="models/t.yml",
    )


def _table(mt, checks):
    return mt.Node(
        unique_id=CAT_UID,
        resource_type="table",
        package=None,
        name="t",
        schema="core",
        columns=[mt.Column(name="amount", type="decimal(10,2)", nullable=True,
                           meta={"physical_type": "DECIMAL(10,2)"})],
        checks=checks,
        original_file_path=None,
    )


def _manifest(mt, node, project_name):
    return mt.Manifest(
        metadata=mt.new_metadata(),
        project_name=project_name,
        target_name="dev",
        adapter_type="duckdb",
        defaults={"enforcement": "auto", "strict_constraints": False},
        nodes={node.unique_id: node},
    )


CONSTRAINT_KINDS = ("drop_constraint", "add_constraint", "validate_constraint")


def _constraint_changes(change_set):
    return [c for c in field(change_set, "changes") if field(c, "kind") in CONSTRAINT_KINDS]


def test_named_check_with_changed_expression_is_dropped_then_added():
    mt, dc = _deps()
    manifest = _manifest(mt, _entity(mt, [mt.Check(name="ck_t_1", expression="amount >= 0")]), "shop")
    previous = _manifest(mt, _entity(mt, [mt.Check(name="ck_t_1", expression="amount > 0")]), "shop")
    catalog = _manifest(mt, _table(mt, [mt.Check(name="ck_t_1", expression="(amount > 0)")]), None)
    modes = {UID: {"ck_t_1": "native"}}

    result = diff_engine.diff(manifest, catalog, _dialect(dc, True), modes, previous=previous)

    changes = _constraint_changes(result)
    kinds = [field(c, "kind") for c in changes]
    assert kinds == ["drop_constraint", "add_constraint"], kinds

    drop, add = changes
    assert field(drop, "constraint") == "ck_t_1"
    assert field(add, "constraint") == "ck_t_1"
    assert field(drop, "detail")["name"] == "ck_t_1"


def test_unnamed_dialect_matches_equivalent_expression_without_changes():
    mt, dc = _deps()
    manifest = _manifest(mt, _entity(mt, [mt.Check(name="ck_t_1", expression="amount >= 0")]), "shop")
    catalog = _manifest(mt, _table(mt, [mt.Check(name="t_amount_check", expression="(amount >= 0)")]), None)
    modes = {UID: {"ck_t_1": "native"}}

    result = diff_engine.diff(manifest, catalog, _dialect(dc, False), modes)

    changes = _constraint_changes(result)
    assert changes == [], [(field(c, "kind"), field(c, "constraint")) for c in changes]