# hotdocs-criterion: sha256:ddef5fd8639a4a2df17c8cb53193d16b56ba2d1e1ef21b81e5bcca11941672e2
import dataclasses
import importlib.util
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


def _gen_candidates():
    seen = []
    try:
        here = Path(diff_engine.__file__).resolve()
        for p in here.parents:
            if p.name == "gen" and p not in seen:
                seen.append(p)
    except Exception:
        pass
    for root in [Path.cwd()] + list(Path(__file__).resolve().parents):
        g = root / "gen"
        if g.is_dir() and g not in seen:
            seen.append(g)
    return seen


def _module_has(mod, names):
    return isinstance(mod, types.ModuleType) and all(hasattr(mod, n) for n in names)


def _load_dep(slug, required):
    module_name = slug.replace("-", "_")
    # Prefer the copy diff_engine itself already holds, so classes are shared.
    for value in list(vars(diff_engine).values()):
        if _module_has(value, required):
            return value
    existing = sys.modules.get(module_name)
    if _module_has(existing, required):
        return existing
    for gen in _gen_candidates():
        base = gen / slug
        flat = base / (module_name + ".py")
        pkg = base / module_name / "__init__.py"
        path = flat if flat.is_file() else pkg
        if path.is_file():
            return load_module(str(path), module_name)
    raise RuntimeError("cannot locate dependency " + slug)


_DEPS = {}


def _mt():
    if "mt" not in _DEPS:
        _DEPS["mt"] = _load_dep("manifest-types", ["Manifest", "Node", "Column", "Check"])
    return _DEPS["mt"]


def _dc():
    if "dc" not in _DEPS:
        _mt()
        _DEPS["dc"] = _load_dep("dialect-core", ["BaseDialect"])
    return _DEPS["dc"]


UID = "entity.p.t"
CAT_UID = "table.core.t"


def _dialect():
    d = _dc().BaseDialect()
    caps = d.capabilities
    if dataclasses.is_dataclass(caps):
        d.capabilities = dataclasses.replace(caps, constraint_names=False)
    else:
        caps.constraint_names = False
    return d


def _manifest(entity_expr):
    mt = _mt()
    node = mt.Node(
        unique_id=UID,
        resource_type="entity",
        package="p",
        name="t",
        schema="core",
        columns=[
            mt.Column(name="kind", type="string"),
            mt.Column(name="other", type="string"),
        ],
        checks=[mt.Check(name="ck_t_1", expression=entity_expr, enforcement="native")],
        original_file_path="models/t.yml",
    )
    return mt.Manifest(
        metadata=mt.new_metadata(),
        project_name="p",
        target_name="dev",
        adapter_type="duckdb",
        defaults={"enforcement": "auto", "strict_constraints": False},
        nodes={UID: node},
    )


def _catalog(catalog_expr, meta=None):
    mt = _mt()
    node = mt.Node(
        unique_id=CAT_UID,
        resource_type="table",
        package=None,
        name="t",
        schema="core",
        meta=dict(meta or {}),
        columns=[
            mt.Column(name="kind", type="string", meta={"physical_type": "VARCHAR"}),
            mt.Column(name="other", type="string", meta={"physical_type": "VARCHAR"}),
        ],
        checks=[mt.Check(name="t_kind_check", expression=catalog_expr)],
        original_file_path=None,
    )
    return mt.Manifest(
        metadata=mt.new_metadata(),
        project_name=None,
        target_name="dev",
        adapter_type="duckdb",
        defaults={"enforcement": "auto", "strict_constraints": False},
        nodes={CAT_UID: node},
    )


def _modes():
    return {UID: {"ck_t_1": "native"}}


def _run(catalog_expr, entity_expr, meta=None):
    result = diff_engine.diff(
        _manifest(entity_expr), _catalog(catalog_expr, meta), _dialect(), _modes()
    )
    return list(field(result, "changes"))


def _detail(change):
    d = field(change, "detail")
    if d is None:
        return {}
    return d if isinstance(d, dict) else dict(vars(d))


def _drop(changes):
    found = [
        c for c in changes
        if field(c, "kind") == "drop_constraint"
        and _detail(c).get("name") == "t_kind_check"
    ]
    assert len(found) == 1, changes
    return found[0]


def _add(changes):
    found = [
        c for c in changes
        if field(c, "kind") == "add_constraint" and field(c, "constraint") == "ck_t_1"
    ]
    assert len(found) == 1, changes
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
def test_non_widening_check_has_no_widens(catalog_expr, entity_expr):
    changes = _run(catalog_expr, entity_expr)
    _drop(changes)
    add = _add(changes)
    assert "widens" not in _detail(add)


def test_unvalidated_dropped_check_never_widened():
    changes = _run(
        "(kind IN ('a'))",
        "kind IN ('a', 'b')",
        meta={"unvalidated_constraints": ["t_kind_check"]},
    )
    _drop(changes)
    add = _add(changes)
    assert "widens" not in _detail(add)


def test_validated_dropped_check_is_widened():
    changes = _run("(kind IN ('a'))", "kind IN ('a', 'b')")
    _drop(changes)
    add = _add(changes)
    assert _detail(add).get("widens") == "t_kind_check"