# hotdocs-criterion: sha256:6ff239af370f2b29b6e4bf488930d0e9e7f61937b8bad027520e9700dbeab481
import dataclasses
import importlib.util
import os
import sys
import types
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


def _is_mt(m):
    return all(hasattr(m, a) for a in ("Manifest", "Node", "Column", "Check", "new_metadata"))


def _is_dc(m):
    return hasattr(m, "BaseDialect") and hasattr(m, "Capabilities")


def _modules_from_diff_engine():
    seen = []
    queue = [diff_engine]
    visited = set()
    depth = 0
    while queue and depth < 3:
        nxt = []
        for mod in queue:
            if id(mod) in visited:
                continue
            visited.add(id(mod))
            seen.append(mod)
            for v in list(vars(mod).values()):
                if isinstance(v, types.ModuleType) and id(v) not in visited:
                    name = getattr(v, "__name__", "")
                    if name in sys.builtin_module_names:
                        continue
                    f = getattr(v, "__file__", None)
                    if f is None:
                        continue
                    nxt.append(v)
        queue = nxt
        depth += 1
    return seen


def _candidate_gen_dirs():
    roots = []
    start = Path(diff_engine.__file__).resolve()
    for p in start.parents:
        if p.name == "gen":
            roots.append(p)
        if (p / "gen").is_dir():
            roots.append(p / "gen")
    cwd = Path(os.getcwd()).resolve()
    for p in [cwd] + list(cwd.parents):
        if (p / "gen").is_dir():
            roots.append(p / "gen")
    out = []
    for r in roots:
        if r not in out:
            out.append(r)
    return out


def _find_dep_file(slug):
    names = [slug.replace("-", "_"), "comp_" + slug.replace("-", "_")]
    dirs = [slug, "comp-" + slug]
    for gen in _candidate_gen_dirs():
        for d in dirs:
            for n in names:
                flat = gen / d / (n + ".py")
                if flat.is_file():
                    return flat, n
                pkg = gen / d / n / "__init__.py"
                if pkg.is_file():
                    return pkg, n
        for n in names:
            for hit in sorted(gen.glob("*/" + n + ".py")):
                return hit, n
            for hit in sorted(gen.glob("*/" + n + "/__init__.py")):
                return hit, n
    return None, None


def _load_dep(slug, predicate):
    for mod in _modules_from_diff_engine():
        if predicate(mod):
            return mod
    for mod in list(sys.modules.values()):
        if isinstance(mod, types.ModuleType) and predicate(mod):
            return mod
    path, module_name = _find_dep_file(slug)
    if path is None:
        raise RuntimeError("cannot locate dependency " + repr(slug))
    existing = sys.modules.get(module_name)
    if existing is not None:
        f = getattr(existing, "__file__", None)
        if f is not None and Path(f).resolve() == path.resolve():
            return existing
    return load_module(str(path), module_name)


@pytest.fixture(scope="module")
def deps():
    mt = _load_dep("manifest-types", _is_mt)
    dc = _load_dep("dialect-core", _is_dc)
    return mt, dc


def _make_dialect(dc):
    base_caps = getattr(dc.BaseDialect, "capabilities", None)
    if not dataclasses.is_dataclass(base_caps):
        base_caps = dc.BaseDialect().capabilities
    caps = dataclasses.replace(base_caps, dialect="duckdb", constraint_names=False)
    cls = type(
        "FakeDialect",
        (dc.BaseDialect,),
        {"name": "duckdb", "variant": None, "capabilities": caps},
    )
    return cls()


def _columns(mt):
    return [
        mt.Column(name="kind", type="string"),
        mt.Column(name="other", type="string"),
    ]


def _manifest(mt, nodes, project_name):
    return mt.Manifest(
        metadata=mt.new_metadata(),
        project_name=project_name,
        target_name="dev",
        adapter_type="duckdb",
        defaults={"enforcement": "auto", "strict_constraints": False},
        nodes=nodes,
    )


def _run(deps, catalog_expr, entity_expr, unvalidated=None):
    mt, dc = deps
    entity = mt.Node(
        unique_id="entity.shop.t",
        resource_type="entity",
        package="shop",
        name="t",
        schema="core",
        columns=_columns(mt),
        checks=[mt.Check(name="ck_t_1", expression=entity_expr, enforcement="native")],
        original_file_path="models/t.yml",
    )
    meta = {}
    if unvalidated is not None:
        meta["unvalidated_constraints"] = list(unvalidated)
    table = mt.Node(
        unique_id="table.core.t",
        resource_type="table",
        package=None,
        name="t",
        schema="core",
        meta=meta,
        columns=_columns(mt),
        checks=[mt.Check(name="t_kind_check", expression=catalog_expr, enforcement="native")],
        original_file_path=None,
    )
    manifest = _manifest(mt, {"entity.shop.t": entity}, "shop")
    catalog = _manifest(mt, {"table.core.t": table}, None)
    modes = {"entity.shop.t": {"ck_t_1": "native"}}
    cs = diff_engine.diff(manifest, catalog, _make_dialect(dc), modes)
    return list(field(cs, "changes"))


def _find(changes, kind, constraint):
    found = [
        c for c in changes
        if field(c, "kind") == kind and field(c, "constraint") == constraint
    ]
    assert len(found) == 1, (kind, constraint, changes)
    return found[0]


@pytest.mark.parametrize(
    "catalog_expr,entity_expr",
    [
        ("(kind IN ('a', 'b'))", "kind IN ('a')"),
        ("(kind IN ('a', 'b'))", "kind IN ('a', 'c')"),
        ("(kind IN ('a'))", "kind IN ('A', 'b')"),
        ("(kind IN ('a'))", "other IN ('a', 'b')"),
        ("(kind NOT IN ('a'))", "kind NOT IN ('a', 'b')"),
        ("(length(kind) > 1)", "kind IN ('a', 'b')"),
    ],
)
def test_non_widening_has_no_widens(deps, catalog_expr, entity_expr):
    changes = _run(deps, catalog_expr, entity_expr)
    _find(changes, "drop_constraint", "t_kind_check")
    add = _find(changes, "add_constraint", "ck_t_1")
    assert "widens" not in field(add, "detail")


def test_unvalidated_dropped_check_never_qualifies(deps):
    changes = _run(deps, "(kind IN ('a'))", "kind IN ('a', 'b')", unvalidated=["t_kind_check"])
    _find(changes, "drop_constraint", "t_kind_check")
    add = _find(changes, "add_constraint", "ck_t_1")
    assert "widens" not in field(add, "detail")


def test_widening_without_unvalidated_meta_has_widens(deps):
    changes = _run(deps, "(kind IN ('a'))", "kind IN ('a', 'b')")
    _find(changes, "drop_constraint", "t_kind_check")
    add = _find(changes, "add_constraint", "ck_t_1")
    detail = field(add, "detail")
    assert "widens" in detail
    assert detail["widens"] == "t_kind_check"