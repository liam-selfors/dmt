# hotdocs-criterion: sha256:e4965c537f11f95a664137ca013224668c753bda12d5067e4f02ac039ae01675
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


def _candidate_paths(slug):
    module_name = slug.replace("-", "_")
    roots = []
    here = Path(diff_engine.__file__).resolve()
    for p in here.parents:
        if p.name == "gen":
            roots.append(p)
        roots.append(p / "gen")
    roots.append(Path(os.getcwd()).resolve() / "gen")
    for p in Path(__file__).resolve().parents:
        roots.append(p / "gen")
    seen = set()
    for root in roots:
        key = str(root)
        if key in seen:
            continue
        seen.add(key)
        base = root / slug
        flat = base / (module_name + ".py")
        if flat.is_file():
            yield flat
        pkg = base / module_name / "__init__.py"
        if pkg.is_file():
            yield pkg


_CACHE = {}


def _dependency(slug, required_attr):
    if slug in _CACHE:
        return _CACHE[slug]
    module_name = slug.replace("-", "_")
    existing = sys.modules.get(module_name)
    if existing is not None and hasattr(existing, required_attr):
        _CACHE[slug] = existing
        return existing
    for path in _candidate_paths(slug):
        existing = sys.modules.get(module_name)
        existing_file = getattr(existing, "__file__", None) if existing is not None else None
        if existing_file and os.path.realpath(existing_file) == os.path.realpath(str(path)):
            _CACHE[slug] = existing
            return existing
        module = load_module(str(path), module_name)
        _CACHE[slug] = module
        return module
    raise RuntimeError("cannot locate dependency " + repr(slug))


def mt():
    return _dependency("manifest-types", "Manifest")


def dc():
    return _dependency("dialect-core", "BaseDialect")


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


ENTITY_ID = "entity.shop.t"
CATALOG_ID = "table.core.t"


def make_dialect():
    dialect = dc().BaseDialect()
    caps = dataclasses.replace(dialect.capabilities, constraint_names=False)
    try:
        dialect.capabilities = caps
    except AttributeError:
        base_cls = type(dialect)
        sub = type("NoNamesDialect", (base_cls,), {"capabilities": property(lambda self: caps)})
        dialect = sub()
    assert dialect.capabilities.constraint_names is False
    return dialect


def make_manifest(nodes, project_name):
    m = mt()
    return m.Manifest(
        metadata=m.new_metadata(),
        project_name=project_name,
        target_name="dev",
        adapter_type="duckdb",
        defaults={"enforcement": "auto", "strict_constraints": False},
        nodes=nodes,
    )


def make_desired(entity_expr):
    m = mt()
    node = m.Node(
        unique_id=ENTITY_ID,
        resource_type="entity",
        package="shop",
        name="t",
        schema="core",
        columns=[
            m.Column(name="kind", type="string"),
            m.Column(name="other", type="string"),
        ],
        checks=[m.Check(name="ck_t_1", expression=entity_expr, enforcement="native")],
        original_file_path="models/t.yml",
    )
    return make_manifest({ENTITY_ID: node}, "shop")


def make_catalog(catalog_expr, meta=None):
    m = mt()
    node = m.Node(
        unique_id=CATALOG_ID,
        resource_type="table",
        package=None,
        name="t",
        schema="core",
        meta=dict(meta or {}),
        columns=[
            m.Column(name="kind", type="string", meta={"physical_type": "VARCHAR"}),
            m.Column(name="other", type="string", meta={"physical_type": "VARCHAR"}),
        ],
        checks=[m.Check(name="t_kind_check", expression=catalog_expr)],
        original_file_path=None,
    )
    return make_manifest({CATALOG_ID: node}, None)


MODES = {ENTITY_ID: {"ck_t_1": "native"}}


def run_diff(catalog_expr, entity_expr, meta=None):
    result = diff_engine.diff(
        make_desired(entity_expr),
        make_catalog(catalog_expr, meta),
        make_dialect(),
        MODES,
    )
    return list(field(result, "changes"))


def find_drop(changes):
    found = []
    for c in changes:
        if field(c, "kind") != "drop_constraint":
            continue
        detail = field(c, "detail") or {}
        if detail.get("name") == "t_kind_check" or field(c, "constraint") == "t_kind_check":
            found.append(c)
    return found


def find_add(changes):
    found = []
    for c in changes:
        if field(c, "kind") != "add_constraint":
            continue
        if field(c, "constraint") == "ck_t_1":
            found.append(c)
    return found


def describe(changes):
    return [(field(c, "kind"), field(c, "constraint"), field(c, "detail")) for c in changes]


@pytest.mark.parametrize(
    "catalog_expr, entity_expr",
    [
        ("(kind IN ('a', 'b'))", "kind IN ('a')"),
        ("(kind IN ('a', 'b'))", "kind IN ('a', 'c')"),
        ("(kind IN ('a'))", "kind IN ('A', 'b')"),
        ("(kind IN ('a'))", "other IN ('a', 'b')"),
        ("(kind NOT IN ('a'))", "kind NOT IN ('a', 'b')"),
        ("(length(kind) > 1)", "kind IN ('a', 'b')"),
    ],
)
def test_non_widening_check_has_no_widens(catalog_expr, entity_expr):
    changes = run_diff(catalog_expr, entity_expr)
    drops = find_drop(changes)
    adds = find_add(changes)
    assert len(drops) == 1, describe(changes)
    assert len(adds) == 1, describe(changes)
    detail = field(adds[0], "detail") or {}
    assert "widens" not in detail, describe(changes)


def test_unvalidated_dropped_check_never_qualifies():
    changes = run_diff(
        "(kind IN ('a'))",
        "kind IN ('a', 'b')",
        meta={"unvalidated_constraints": ["t_kind_check"]},
    )
    adds = find_add(changes)
    assert len(adds) == 1, describe(changes)
    detail = field(adds[0], "detail") or {}
    assert "widens" not in detail, describe(changes)


def test_validated_dropped_check_is_widened():
    changes = run_diff("(kind IN ('a'))", "kind IN ('a', 'b')")
    adds = find_add(changes)
    assert len(adds) == 1, describe(changes)
    detail = field(adds[0], "detail") or {}
    assert detail.get("widens") == "t_kind_check", describe(changes)