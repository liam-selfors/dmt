# hotdocs-criterion: sha256:567e3c8df4766cb5c9aa410c80dea65dfea9d32a24412ea1153a420d2c3e0f46
"""AC-DIFF-016: check matching by name or equivalent expression (R-DIFF-007)."""

import copy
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


def _gen_dirs():
    found = []
    starts = []
    try:
        starts.append(Path(diff_engine.__file__).resolve())
    except Exception:
        pass
    starts.append(Path(os.getcwd()).resolve() / "x")
    for start in starts:
        for p in start.parents:
            if p.name == "gen" and p not in found:
                found.append(p)
            cand = p / "gen"
            if cand.is_dir() and cand not in found:
                found.append(cand)
    return found


def _dep_path(slug):
    module_name = slug.replace("-", "_")
    for gen in _gen_dirs():
        base = gen / slug
        flat = base / (module_name + ".py")
        if flat.is_file():
            return flat
        pkg = base / module_name / "__init__.py"
        if pkg.is_file():
            return pkg
    return None


def _load_dep(slug):
    module_name = slug.replace("-", "_")
    existing = sys.modules.get(module_name)
    if existing is not None and getattr(existing, "__file__", None):
        return existing
    path = _dep_path(slug)
    if path is None:
        pytest.fail("cannot locate dependency " + slug)
    return load_module(str(path), module_name)


_DEPS = {}


def _deps():
    if not _DEPS:
        _DEPS["mt"] = _load_dep("manifest-types")
        _DEPS["dc"] = _load_dep("dialect-core")
    return _DEPS["mt"], _DEPS["dc"]


UID = "entity.shop.t"
CAT_UID = "table.core.t"


def _columns(mt, physical=False):
    cols = []
    for name, typ, phys in [
        ("a", "integer", "INTEGER"),
        ("b", "integer", "INTEGER"),
        ("x", "integer", "INTEGER"),
        ("amount", "decimal(12,2)", "DECIMAL(12,2)"),
    ]:
        meta = {"physical_type": phys} if physical else {}
        cols.append(mt.Column(name=name, type=typ, nullable=True, meta=meta))
    return cols


def _entity(mt, check_name, expression):
    return mt.Node(
        unique_id=UID,
        resource_type="entity",
        package="shop",
        name="t",
        database=None,
        schema="core",
        columns=_columns(mt),
        checks=[mt.Check(name=check_name, expression=expression, enforcement="native")],
        original_file_path="models/t.yml",
    )


def _catalog_node(mt, check_name, expression):
    return mt.Node(
        unique_id=CAT_UID,
        resource_type="table",
        package=None,
        name="t",
        database=None,
        schema="core",
        columns=_columns(mt, physical=True),
        checks=[mt.Check(name=check_name, expression=expression, enforcement="auto")],
        original_file_path=None,
    )


def _manifest(mt, node, adapter, project_name):
    return mt.Manifest(
        metadata=mt.new_metadata(),
        project_name=project_name,
        target_name="dev",
        adapter_type=adapter,
        defaults={"enforcement": "auto", "strict_constraints": False},
        nodes={node.unique_id: node},
    )


def _dialect(dc, letter):
    if letter == "D":
        dname, constraint_names = "duckdb", False
    else:
        dname, constraint_names = "postgres", True

    class TestDialect(dc.BaseDialect):
        name = dname

    d = TestDialect(quoting=False)
    try:
        d.name = dname
    except Exception:
        pass
    caps = copy.deepcopy(d.capabilities)
    caps.dialect = dname
    caps.constraint_names = constraint_names
    try:
        d.capabilities = caps
    except Exception:
        pass
    return d


CASES = [
    ("D", "a is null or a >= b", "t_a_check", "((a IS NULL) OR (a >= b))", None),
    ("D", "a <> 0 and b <= 24", "t_a_check", '(("A" != 0) AND (b <= 24))', None),
    ("D", "(a + b) * x > 0", "t_a_check", "((a + (b * x)) > 0)", None),
    ("D", "amount >=> 0", "t_a_check", "(AMOUNT >=> 0)", None),
    ("D", "amount >=> 0", "t_a_check", "(amount >=> 1)", None),
    ("P", "(a >= 0) AND (a <= 10)", "ck_t_1", "((a >= 0) AND (a <= 10))", "a >= 0 and a <= 10"),
    ("P", "a >= 0 and a <= 10", "ck_t_1", "((a >= 0) AND (a < 10))", "a >= 0 and a < 10"),
]


def _run_case(index):
    mt, dc = _deps()
    letter, desired, cat_name, cat_expr, prev_expr = CASES[index - 1]
    dialect = _dialect(dc, letter)
    adapter = "duckdb" if letter == "D" else "postgres"
    manifest = _manifest(mt, _entity(mt, "ck_t_1", desired), adapter, "shop")
    catalog = _manifest(mt, _catalog_node(mt, cat_name, cat_expr), adapter, None)
    previous = _manifest(
        mt,
        _entity(mt, "ck_t_1", desired if prev_expr is None else prev_expr),
        adapter,
        "shop",
    )
    modes = {UID: {"ck_t_1": "native"}}
    result = diff_engine.diff(manifest, catalog, dialect, modes, previous=previous)
    out = []
    for ch in field(result, "changes"):
        kind = field(ch, "kind")
        if kind not in ("add_constraint", "drop_constraint"):
            continue
        name = field(ch, "constraint")
        if name is None:
            detail = field(ch, "detail") or {}
            name = detail.get("name")
        out.append((kind, name))
    return out


@pytest.mark.parametrize("index", [1, 2, 4, 6])
def test_equivalent_checks_give_no_change(index):
    assert _run_case(index) == []


@pytest.mark.parametrize("index", [3, 5])
def test_non_equivalent_unnamed_checks_replaced(index):
    changes = _run_case(index)
    assert sorted(changes) == sorted(
        [("add_constraint", "ck_t_1"), ("drop_constraint", "t_a_check")]
    )


def test_named_check_changed_expression_drops_then_adds():
    changes = _run_case(7)
    assert changes == [("drop_constraint", "ck_t_1"), ("add_constraint", "ck_t_1")]