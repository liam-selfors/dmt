# hotdocs-criterion: sha256:f1ce84912d7733a8175a1d67b18945b25226075d01afd2deb25a7708541d53ac
import copy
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


def _candidate_roots():
    roots = []
    seen = set()

    def add(p):
        try:
            p = Path(p).resolve()
        except Exception:
            return
        if str(p) not in seen:
            seen.add(str(p))
            roots.append(p)

    here = Path(diff_engine.__file__).resolve()
    for p in here.parents:
        if p.name == "gen":
            add(p.parent)
    add(Path.cwd())
    for p in Path.cwd().resolve().parents:
        add(p)
    for p in here.parents:
        add(p)
    for p in Path(__file__).resolve().parents:
        add(p)
    return roots


def _find_dep(slug):
    module_name = slug.replace("-", "_")
    for root in _candidate_roots():
        base = root / "gen" / slug
        flat = base / (module_name + ".py")
        if flat.is_file():
            return root, flat
        pkg = base / module_name / "__init__.py"
        if pkg.is_file():
            return root, pkg
    return None, None


_CACHE = {}


def _dep(slug):
    if slug in _CACHE:
        return _CACHE[slug]
    module_name = slug.replace("-", "_")
    root, path = _find_dep(slug)
    if path is None:
        pytest.fail("cannot locate dependency " + slug)
    existing = sys.modules.get(module_name)
    if existing is not None and getattr(existing, "__file__", None):
        if os.path.realpath(existing.__file__) == os.path.realpath(str(path)):
            _CACHE[slug] = (root, existing)
            return _CACHE[slug]
    mod = load_module(str(path), module_name)
    _CACHE[slug] = (root, mod)
    return _CACHE[slug]


def _mt():
    return _dep("manifest-types")[1]


def _dc():
    return _dep("dialect-core")[1]


def _repo_root():
    return str(_dep("manifest-types")[0])


def _make_dialect(name, constraint_names):
    dc = _dc()

    class _Dialect(dc.BaseDialect):
        pass

    try:
        _Dialect.name = name
    except Exception:
        pass
    d = _Dialect(quoting=False)
    caps = d.capabilities
    if dataclasses.is_dataclass(caps):
        caps = dataclasses.replace(caps, dialect=name, constraint_names=constraint_names)
    else:
        caps = copy.copy(caps)
        caps.constraint_names = constraint_names
        caps.dialect = name
    d.capabilities = caps
    try:
        d.name = name
    except Exception:
        pass
    return d


def _columns(catalog=False):
    mt = _mt()
    specs = [("a", "integer", "INTEGER"), ("b", "integer", "INTEGER"),
             ("x", "integer", "INTEGER"), ("amount", "decimal(12,2)", "DECIMAL(12,2)")]
    cols = []
    for name, logical, physical in specs:
        meta = {"physical_type": physical} if catalog else {}
        cols.append(mt.Column(name=name, type=logical, nullable=True, default=None,
                              identity=False, description="", classification=None,
                              tags=[], accepted_values=None, meta=meta, renamed_from=None))
    return cols


def _entity(check_name, check_expr):
    mt = _mt()
    return mt.Node(
        unique_id="entity.shop.t", resource_type="entity", package="shop", name="t",
        database=None, schema="core", source_name=None, description="",
        subject_area=None, tags=[], owner=None, meta={}, columns=_columns(),
        primary_key=None, unique_keys=[], foreign_keys=[],
        checks=[mt.Check(name=check_name, expression=check_expr, enforcement="native")],
        indexes=[], physical={}, grants=[], renamed_from=None,
        original_file_path="models/t.yml",
    )


def _catalog_node(check_name, check_expr):
    mt = _mt()
    return mt.Node(
        unique_id="table.core.t", resource_type="table", package=None, name="t",
        database=None, schema="core", source_name=None, description="",
        subject_area=None, tags=[], owner=None, meta={}, columns=_columns(catalog=True),
        primary_key=None, unique_keys=[], foreign_keys=[],
        checks=[mt.Check(name=check_name, expression=check_expr, enforcement="auto")],
        indexes=[], physical={}, grants=[], renamed_from=None,
        original_file_path=None,
    )


def _manifest(node, project_name, adapter):
    mt = _mt()
    return mt.Manifest(
        metadata=mt.new_metadata(), project_name=project_name, target_name="dev",
        adapter_type=adapter,
        defaults={"enforcement": "auto", "strict_constraints": False},
        nodes={field(node, "unique_id"): node},
    )


SAME = "__same_as_desired__"

CASES = [
    (1, "D", ("ck_t_1", "a is null or a >= b"), ("t_a_check", "((a IS NULL) OR (a >= b))"), SAME),
    (2, "D", ("ck_t_1", "a <> 0 and b <= 24"), ("t_a_check", '(("A" != 0) AND (b <= 24))'), SAME),
    (3, "D", ("ck_t_1", "(a + b) * x > 0"), ("t_a_check", "((a + (b * x)) > 0)"), SAME),
    (4, "D", ("ck_t_1", "amount >=> 0"), ("t_a_check", "(AMOUNT >=> 0)"), SAME),
    (5, "D", ("ck_t_1", "amount >=> 0"), ("t_a_check", "(amount >=> 1)"), SAME),
    (6, "P", ("ck_t_1", "(a >= 0) AND (a <= 10)"), ("ck_t_1", "((a >= 0) AND (a <= 10))"),
     ("ck_t_1", "a >= 0 and a <= 10")),
    (7, "P", ("ck_t_1", "a >= 0 and a <= 10"), ("ck_t_1", "((a >= 0) AND (a < 10))"),
     ("ck_t_1", "a >= 0 and a < 10")),
]


def _run(dialect_key, desired, catalog_check, previous_check):
    if dialect_key == "D":
        dialect = _make_dialect("duckdb", False)
        adapter = "duckdb"
    else:
        dialect = _make_dialect("postgres", True)
        adapter = "postgres"
    manifest = _manifest(_entity(*desired), "shop", adapter)
    catalog = _manifest(_catalog_node(*catalog_check), None, adapter)
    prev_check = desired if previous_check == SAME else previous_check
    previous = _manifest(_entity(*prev_check), "shop", adapter)
    modes = {"entity.shop.t": {"ck_t_1": "native"}}
    result = diff_engine.diff(manifest, catalog, dialect, modes,
                              previous=previous, repo_root=_repo_root())
    changes = list(field(result, "changes"))
    return [c for c in changes
            if field(c, "kind") in ("add_constraint", "drop_constraint")]


def _names(change):
    names = set()
    constraint = field(change, "constraint")
    if constraint is not None:
        names.add(constraint)
    detail = field(change, "detail") or {}
    if isinstance(detail, dict) and detail.get("name") is not None:
        names.add(detail["name"])
    return names


def _case(n):
    return next(c for c in CASES if c[0] == n)


@pytest.mark.parametrize("n", [1, 2, 4, 6])
def test_no_check_changes(n):
    _, d, desired, cat, prev = _case(n)
    cons = _run(d, desired, cat, prev)
    assert cons == [], "case " + str(n) + ": unexpected constraint changes " + repr(cons)


@pytest.mark.parametrize("n", [3, 5])
def test_add_and_drop(n):
    _, d, desired, cat, prev = _case(n)
    cons = _run(d, desired, cat, prev)
    adds = [c for c in cons if field(c, "kind") == "add_constraint"]
    drops = [c for c in cons if field(c, "kind") == "drop_constraint"]
    assert len(adds) == 1 and len(drops) == 1, "case " + str(n) + ": " + repr(cons)
    assert "ck_t_1" in _names(adds[0])
    assert "t_a_check" in _names(drops[0])
    assert len(cons) == 2


def test_case_7_drop_then_add():
    _, d, desired, cat, prev = _case(7)
    cons = _run(d, desired, cat, prev)
    assert [field(c, "kind") for c in cons] == ["drop_constraint", "add_constraint"], repr(cons)
    assert "ck_t_1" in _names(cons[0])
    assert "ck_t_1" in _names(cons[1])