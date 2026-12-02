# hotdocs-criterion: sha256:331c4adf22499ce065d8108d7a08b9ce44eb78939f41dabdfed58d56d73c0f91
import dataclasses
import importlib.util
import os
import sys
from pathlib import Path

import pytest

import diff_engine


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


_CACHE = {}


def _gen_candidates():
    anchors = []
    try:
        anchors.append(Path(diff_engine.__file__).resolve())
    except Exception:
        pass
    anchors.append(Path(__file__).resolve())
    anchors.append(Path(os.getcwd()).resolve() / "x")
    seen = []
    for anchor in anchors:
        for p in anchor.parents:
            if p.name == "gen" and p not in seen:
                seen.append(p)
            cand = p / "gen"
            if cand.is_dir() and cand not in seen:
                seen.append(cand)
    return seen


def _dep(slug):
    module_name = slug.replace("-", "_")
    if module_name in _CACHE:
        return _CACHE[module_name]
    existing = sys.modules.get(module_name)
    if existing is not None and getattr(existing, "__file__", None):
        _CACHE[module_name] = existing
        return existing
    for gen in _gen_candidates():
        base = gen / slug
        flat = base / (module_name + ".py")
        pkg = base / module_name / "__init__.py"
        path = flat if flat.is_file() else pkg
        if path.is_file():
            module = load_module(str(path), module_name)
            _CACHE[module_name] = module
            return module
    raise RuntimeError("cannot locate dependency " + slug)


UID = "entity.shop.t"


def make_dialect(name, constraint_names):
    dc = _dep("dialect-core")
    caps = dataclasses.replace(dc.BaseDialect().capabilities,
                               constraint_names=constraint_names, dialect=name)

    class _Dialect(dc.BaseDialect):
        pass

    _Dialect.name = name
    d = _Dialect()
    try:
        d.name = name
    except Exception:
        pass
    try:
        d.capabilities = caps
    except Exception:
        _Dialect.capabilities = caps
    return d


def columns(catalog=False):
    mt = _dep("manifest-types")
    specs = [("a", "integer", "INTEGER"), ("b", "integer", "INTEGER"),
             ("x", "integer", "INTEGER"), ("amount", "decimal(12,2)", "DECIMAL(12,2)")]
    cols = []
    for name, logical, physical in specs:
        meta = {"physical_type": physical} if catalog else {}
        cols.append(mt.Column(name=name, type=logical, nullable=True, default=None,
                              identity=False, description="", classification=None,
                              tags=[], accepted_values=None, meta=meta, renamed_from=None))
    return cols


def entity_node(check_name, expression):
    mt = _dep("manifest-types")
    return mt.Node(unique_id=UID, resource_type="entity", package="shop", name="t",
                   database=None, schema="core", source_name=None, description="",
                   subject_area=None, tags=[], owner=None, meta={},
                   columns=columns(), primary_key=None, unique_keys=[], foreign_keys=[],
                   checks=[mt.Check(name=check_name, expression=expression, enforcement="native")],
                   indexes=[], physical={}, grants=[], renamed_from=None,
                   original_file_path="models/t.yml")


def catalog_node(check_name, expression):
    mt = _dep("manifest-types")
    return mt.Node(unique_id="table.core.t", resource_type="table", package=None, name="t",
                   database=None, schema="core", source_name=None, description="",
                   subject_area=None, tags=[], owner=None, meta={},
                   columns=columns(catalog=True), primary_key=None, unique_keys=[],
                   foreign_keys=[],
                   checks=[mt.Check(name=check_name, expression=expression, enforcement="native")],
                   indexes=[], physical={}, grants=[], renamed_from=None,
                   original_file_path=None)


def manifest(project_name, adapter, nodes):
    mt = _dep("manifest-types")
    return mt.Manifest(metadata=mt.new_metadata(), project_name=project_name,
                       target_name="dev", adapter_type=adapter,
                       defaults={"enforcement": "auto", "strict_constraints": False},
                       nodes={n.unique_id: n for n in nodes})


CASES = [
    ("D", "a is null or a >= b", "((a IS NULL) OR (a >= b))", None),
    ("D", "a <> 0 and b <= 24", '(("A" != 0) AND (b <= 24))', None),
    ("D", "(a + b) * x > 0", "((a + (b * x)) > 0)", None),
    ("D", "amount >=> 0", "(AMOUNT >=> 0)", None),
    ("D", "amount >=> 0", "(amount >=> 1)", None),
    ("P", "(a >= 0) AND (a <= 10)", "((a >= 0) AND (a <= 10))", "a >= 0 and a <= 10"),
    ("P", "a >= 0 and a <= 10", "((a >= 0) AND (a < 10))", "a >= 0 and a < 10"),
]


def run_case(index):
    dialect_key, desired, catalog_expr, previous_expr = CASES[index - 1]
    if dialect_key == "D":
        dialect = make_dialect("duckdb", False)
        adapter = "duckdb"
        catalog_name = "t_a_check"
    else:
        dialect = make_dialect("postgres", True)
        adapter = "postgres"
        catalog_name = "ck_t_1"
    m = manifest("shop", adapter, [entity_node("ck_t_1", desired)])
    cat = manifest(None, adapter, [catalog_node(catalog_name, catalog_expr)])
    prev_text = desired if previous_expr is None else previous_expr
    prev = manifest("shop", adapter, [entity_node("ck_t_1", prev_text)])
    modes = {UID: {"ck_t_1": "native"}}
    cs = diff_engine.diff(m, cat, dialect, modes, previous=prev)
    changes = field(cs, "changes")
    return [c for c in changes
            if field(c, "kind") in ("add_constraint", "drop_constraint")]


def constraint_name(change):
    name = field(change, "constraint")
    if field(change, "kind") == "drop_constraint":
        detail = field(change, "detail") or {}
        if isinstance(detail, dict) and detail.get("name"):
            return detail["name"]
    return name


@pytest.mark.parametrize("index", [1, 2, 4, 6])
def test_no_check_changes(index):
    assert run_case(index) == []


@pytest.mark.parametrize("index", [3, 5])
def test_add_and_drop(index):
    changes = run_case(index)
    kinds = sorted((field(c, "kind"), constraint_name(c)) for c in changes)
    assert kinds == [("add_constraint", "ck_t_1"), ("drop_constraint", "t_a_check")]


def test_case_7_drop_then_add():
    changes = run_case(7)
    assert [(field(c, "kind"), constraint_name(c)) for c in changes] == [
        ("drop_constraint", "ck_t_1"),
        ("add_constraint", "ck_t_1"),
    ]