# hotdocs-criterion: sha256:c5ebf2e4a5c4a85dc231a1b776cfb085b1052fe618185a4ea60c9b64980e9580
"""AC-DIFF-028: raw-SQL defaults (default_sql) compared with default_printed
by expression equivalence, casts counting, against a postgres-named dialect."""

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


def _gen_dirs():
    dirs = []
    try:
        here = Path(diff_engine.__file__).resolve()
        for p in here.parents:
            if p.name == "gen":
                dirs.append(p)
    except Exception:
        pass
    for start in (Path(__file__).resolve(), Path.cwd().resolve()):
        for p in [start] + list(start.parents):
            cand = p / "gen"
            if cand.is_dir() and cand not in dirs:
                dirs.append(cand)
    return dirs


def _dep_file(slug):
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


def _from_diff_engine(attr):
    for value in list(vars(diff_engine).values()):
        if isinstance(value, types.ModuleType) and hasattr(value, attr):
            return value
    return None


def _load_dep(slug, marker_attr):
    module_name = slug.replace("-", "_")
    # Prefer the very module diff_engine itself loaded, so classes are shared.
    found = _from_diff_engine(marker_attr)
    if found is not None:
        return found
    path = _dep_file(slug)
    existing = sys.modules.get(module_name)
    if existing is not None and hasattr(existing, marker_attr):
        existing_file = getattr(existing, "__file__", None)
        if path is None or (
            existing_file
            and os.path.realpath(existing_file) == os.path.realpath(str(path))
        ):
            return existing
    if path is None:
        pytest.fail("cannot locate dependency " + repr(slug))
    return load_module(str(path), module_name)


_DEPS = {}


def _deps():
    if not _DEPS:
        _DEPS["mt"] = _load_dep("manifest-types", "Manifest")
        _DEPS["dc"] = _load_dep("dialect-core", "BaseDialect")
    return _DEPS["mt"], _DEPS["dc"]


def _make_pg():
    _, dc = _deps()
    BaseDialect = dc.BaseDialect
    base_caps = BaseDialect.capabilities
    if not dataclasses.is_dataclass(base_caps) or isinstance(base_caps, type):
        base_caps = BaseDialect().capabilities
    pg_caps = dataclasses.replace(base_caps, dialect="postgres")

    class Pg(BaseDialect):
        name = "postgres"
        variant = None
        capabilities = pg_caps

    return Pg()


TYPES = {
    "a": "uuid",
    "b": "integer",
    "c": "string",
    "d": "boolean",
    "e": "date",
    "f": "decimal(18,2)",
    "g": "string",
}

PRINTED = [
    ("a", "gen_random_uuid()"),
    ("b", "(1 + 1)"),
    ("c", "lower('X'::text)"),
    ("d", "true"),
    ("e", "('2020-01-01'::date + 1)"),
    ("f", "(5 / 2)"),
    ("g", "'a'::text"),
]

DESIRED = [
    ("a", "GEN_RANDOM_UUID ( )"),
    ("b", "1+1"),
    ("c", "lower('X')"),
    ("d", "true"),
    ("e", "'2020-01-01'::date + 1"),
    ("f", "'5'::numeric / 2"),
    ("g", "'a'"),
]


def _manifest(nodes, project_name):
    mt, _ = _deps()
    return mt.Manifest(
        metadata=mt.new_metadata(),
        project_name=project_name,
        target_name="dev",
        adapter_type="postgres",
        defaults={"enforcement": "auto", "strict_constraints": False},
        nodes=nodes,
    )


def _desired_manifest():
    mt, _ = _deps()
    cols = [
        mt.Column(name=n, type=TYPES[n], nullable=True, default=d, default_sql=True)
        for n, d in DESIRED
    ]
    node = mt.Node(
        unique_id="entity.shop.t",
        resource_type="entity",
        package="shop",
        name="t",
        schema="core",
        columns=cols,
        original_file_path="models/t.yml",
    )
    return _manifest({"entity.shop.t": node}, "shop")


def _catalog(dialect, with_printed):
    mt, _ = _deps()
    cols = []
    for n, printed in PRINTED:
        cols.append(
            mt.Column(
                name=n,
                type=TYPES[n],
                nullable=True,
                default=dialect.normalize_default(printed),
                default_printed=printed if with_printed else None,
            )
        )
    node = mt.Node(
        unique_id="table.core.t",
        resource_type="table",
        package=None,
        name="t",
        schema="core",
        columns=cols,
        original_file_path=None,
    )
    return _manifest({"table.core.t": node}, None)


def _modes():
    return {"entity.shop.t": {}}


def test_ac_diff_028_raw_sql_defaults_compared_with_printed_defaults():
    pg = _make_pg()
    result = diff_engine.diff(_desired_manifest(), _catalog(pg, True), pg, _modes())
    changes = list(field(result, "changes"))
    summary = [(field(c, "kind"), field(c, "column")) for c in changes]
    assert summary == [
        ("alter_column_default", "c"),
        ("alter_column_default", "f"),
        ("alter_column_default", "g"),
    ], summary
    expected = {
        "c": {"from": "lower('X'::text)", "to": "lower('X')", "sql": True},
        "f": {"from": "(5 / 2)", "to": "'5'::numeric / 2", "sql": True},
        "g": {"from": "'a'::text", "to": "'a'", "sql": True},
    }
    for c in changes:
        assert field(c, "relation_key") == "core.t"
        assert field(c, "unique_id") == "entity.shop.t"
        assert dict(field(c, "detail")) == expected[field(c, "column")]


def test_ac_diff_028_falls_back_to_default_when_printed_is_none():
    pg = _make_pg()
    result = diff_engine.diff(_desired_manifest(), _catalog(pg, False), pg, _modes())
    changes = list(field(result, "changes"))
    for_e = [c for c in changes if field(c, "column") == "e"]
    assert for_e == [], [(field(c, "kind"), field(c, "detail")) for c in for_e]