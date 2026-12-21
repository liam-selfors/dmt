# hotdocs-criterion: sha256:83475b5cc2edb64acc9ffb884c939d19571ee8e90aba7a786dba373272d7d84e
"""AC-DIFF-026 (covers R-DIFF-016): checks and indexes are matched by name
as the platform stores them: case-insensitively, after cutting each name to
dialect.capabilities.max_identifier_length characters."""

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


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _candidate_gen_dirs():
    seen = []
    here = Path(diff_engine.__file__).resolve()
    for p in here.parents:
        if p.name == "gen":
            seen.append(p)
    for p in [here.parent] + list(here.parents):
        g = p / "gen"
        if g.is_dir():
            seen.append(g)
    cwd = Path(os.getcwd()).resolve()
    for p in [cwd] + list(cwd.parents):
        g = p / "gen"
        if g.is_dir():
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


_DEPS = {}


def load_dep(slug):
    if slug in _DEPS:
        return _DEPS[slug]
    module_name = slug.replace("-", "_")
    path = _dep_path(slug)
    existing = sys.modules.get(module_name)
    module = None
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file and os.path.realpath(existing_file) == os.path.realpath(str(path)):
            module = existing
    if module is None:
        module = load_module(str(path), module_name)
    _DEPS[slug] = module
    return module


ENTITY_ID = "entity.shop.t"
TABLE_ID = "table.core.t"


def make_dialect(max_len):
    dc = load_dep("dialect-core")
    d = dc.BaseDialect()
    caps = dataclasses.replace(
        d.capabilities,
        constraint_names=True,
        indexes=True,
        max_identifier_length=max_len,
    )
    try:
        d.capabilities = caps
    except AttributeError:
        klass = type("CutNamesDialect", (dc.BaseDialect,), {"capabilities": caps})
        d = klass()
    assert field(d.capabilities, "max_identifier_length") == max_len
    return d


def column(name):
    mt = load_dep("manifest-types")
    return mt.Column(name=name, type="integer", nullable=True)


def catalog_column(name):
    mt = load_dep("manifest-types")
    return mt.Column(name=name, type="integer", nullable=True,
                     meta={"physical_type": "INTEGER"})


def entity(columns, check_expr, index_cols):
    mt = load_dep("manifest-types")
    return mt.Node(
        unique_id=ENTITY_ID,
        resource_type="entity",
        package="shop",
        name="t",
        schema="core",
        columns=[column(c) for c in columns],
        checks=[mt.Check(name="ck_t_amount_positive", expression=check_expr)],
        indexes=[mt.Index(name="ix_t_amount_first", columns=list(index_cols))],
        original_file_path="models/t.yml",
    )


def table(columns):
    mt = load_dep("manifest-types")
    return mt.Node(
        unique_id=TABLE_ID,
        resource_type="table",
        package=None,
        name="t",
        schema="core",
        columns=[catalog_column(c) for c in columns],
        checks=[mt.Check(name="CK_T_AMOUN", expression="(amount > 0)")],
        indexes=[mt.Index(name="ix_t_amoun", columns=["amount"])],
        original_file_path=None,
    )


def manifest(node, project_name="shop"):
    mt = load_dep("manifest-types")
    return mt.Manifest(
        metadata=mt.new_metadata(),
        project_name=project_name,
        target_name="dev",
        adapter_type="postgres",
        defaults={"enforcement": "auto", "strict_constraints": False},
        nodes={field(node, "unique_id"): node},
    )


MODES = {ENTITY_ID: {"ck_t_amount_positive": "native"}}


def first_scenario():
    desired = manifest(entity(["amount"], "amount > 0", ["amount"]))
    previous = manifest(entity(["amount"], "amount > 0", ["amount"]))
    catalog = manifest(table(["amount"]), project_name=None)
    return desired, catalog, previous


def second_scenario():
    desired = manifest(entity(["amount", "other"], "amount >= 0", ["amount", "other"]))
    previous = manifest(entity(["amount", "other"], "amount > 0", ["amount"]))
    catalog = manifest(table(["amount", "other"]), project_name=None)
    return desired, catalog, previous


def changes_of(result):
    return list(field(result, "changes"))


def names_of(change):
    names = set()
    constraint = field(change, "constraint")
    if constraint is not None:
        names.add(constraint)
    detail = field(change, "detail") or {}
    if isinstance(detail, dict) and detail.get("name") is not None:
        names.add(detail["name"])
    return names


def describe(changes):
    return repr([(field(c, "kind"), field(c, "constraint"), field(c, "detail")) for c in changes])


def assert_four_changes(changes):
    kinds = sorted(field(c, "kind") for c in changes)
    assert kinds == sorted(["drop_constraint", "add_constraint", "drop_index", "add_index"]), (
        "unexpected changes: " + describe(changes)
    )
    by_kind = {field(c, "kind"): c for c in changes}

    drop_ck = by_kind["drop_constraint"]
    assert field(drop_ck, "detail")["name"] == "CK_T_AMOUN", describe(changes)

    add_ck = by_kind["add_constraint"]
    assert "ck_t_amount_positive" in names_of(add_ck), describe(changes)

    drop_ix = by_kind["drop_index"]
    assert field(drop_ix, "detail")["name"] == "ix_t_amoun", describe(changes)

    add_ix = by_kind["add_index"]
    assert "ix_t_amount_first" in names_of(add_ix), describe(changes)

    for c in changes:
        assert field(c, "unique_id") in (ENTITY_ID, TABLE_ID)


def test_cut_names_match_and_produce_no_changes():
    desired, catalog, previous = first_scenario()
    result = diff_engine.diff(desired, catalog, make_dialect(10), MODES, previous=previous)
    changes = changes_of(result)
    assert changes == [], describe(changes)


def test_changed_check_and_index_report_full_and_catalog_names():
    desired, catalog, previous = second_scenario()
    result = diff_engine.diff(desired, catalog, make_dialect(10), MODES, previous=previous)
    assert_four_changes(changes_of(result))


def test_full_names_differ_within_63_characters():
    desired, catalog, previous = first_scenario()
    result = diff_engine.diff(desired, catalog, make_dialect(63), MODES, previous=previous)
    assert_four_changes(changes_of(result))