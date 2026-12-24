# hotdocs-criterion: sha256:543424e0a1ae58ac43e440a900376c8d75b91d6fd6aba56cd76754bba10f28af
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


def _gen_candidates():
    seen = []
    here = Path(diff_engine.__file__).resolve()
    for p in here.parents:
        if p.name == "gen":
            seen.append(p)
    cwd = Path(os.getcwd()).resolve()
    for p in [cwd] + list(cwd.parents):
        g = p / "gen"
        if g.is_dir():
            seen.append(g)
    test_here = Path(__file__).resolve()
    for p in test_here.parents:
        g = p / "gen"
        if g.is_dir():
            seen.append(g)
    return seen


def _dep_path(slug):
    module_name = slug.replace("-", "_")
    for gen in _gen_candidates():
        base = gen / slug
        flat = base / (module_name + ".py")
        if flat.is_file():
            return flat
        pkg = base / module_name / "__init__.py"
        if pkg.is_file():
            return pkg
    return None


_CACHE = {}


def _load_dep(slug):
    if slug in _CACHE:
        return _CACHE[slug]
    module_name = slug.replace("-", "_")
    existing = sys.modules.get(module_name)
    path = _dep_path(slug)
    if existing is not None and getattr(existing, "__file__", None):
        if path is None:
            _CACHE[slug] = existing
            return existing
        try:
            if os.path.realpath(existing.__file__) == os.path.realpath(str(path)):
                _CACHE[slug] = existing
                return existing
        except Exception:
            pass
    assert path is not None, "cannot locate dependency " + slug
    mod = load_module(str(path), module_name)
    _CACHE[slug] = mod
    return mod


def _pg():
    dc = _load_dep("dialect-core")

    class Pg(dc.BaseDialect):
        name = "postgres"

    pg = Pg()
    try:
        pg.name = "postgres"
    except Exception:
        pass
    return pg


CATALOG_SPEC = [
    ("a", "uuid", "gen_random_uuid()"),
    ("b", "integer", "(1 + 1)"),
    ("c", "string", "lower('X'::text)"),
    ("d", "boolean", "true"),
    ("e", "date", "('2020-01-01'::date + 1)"),
    ("f", "decimal(10,2)", "(5 / 2)"),
    ("g", "string", "'a'::text"),
]

DESIRED_SPEC = [
    ("a", "uuid", "GEN_RANDOM_UUID ( )"),
    ("b", "integer", "1+1"),
    ("c", "string", "lower('X')"),
    ("d", "boolean", "true"),
    ("e", "date", "'2020-01-01'::date + 1"),
    ("f", "decimal(10,2)", "'5'::numeric / 2"),
    ("g", "string", "'a'"),
]


def _metadata():
    return {
        "dmt_schema_version": 1,
        "dmt_version": "0.0.0",
        "generated_at": "2026-11-16T10:00:00Z",
        "invocation_id": "test",
    }


def _desired_manifest():
    mt = _load_dep("manifest-types")
    cols = [
        mt.Column(name=n, type=t, default=d, default_sql=True)
        for (n, t, d) in DESIRED_SPEC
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
    return mt.Manifest(
        metadata=_metadata(),
        project_name="shop",
        target_name="dev",
        adapter_type="postgres",
        defaults={"enforcement": "auto", "strict_constraints": False},
        nodes={"entity.shop.t": node},
    )


def _catalog_manifest(dialect, with_printed=True):
    mt = _load_dep("manifest-types")
    cols = []
    for (n, t, printed) in CATALOG_SPEC:
        physical = dialect.normalize_physical(dialect.render_type(t))
        cols.append(
            mt.Column(
                name=n,
                type=t,
                default=dialect.normalize_default(printed),
                default_printed=printed if with_printed else None,
                meta={"physical_type": physical},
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
    return mt.Manifest(
        metadata=_metadata(),
        project_name=None,
        target_name="dev",
        adapter_type="postgres",
        defaults={"enforcement": "auto", "strict_constraints": False},
        nodes={"table.core.t": node},
    )


def _default_changes(cs):
    return [ch for ch in field(cs, "changes") if field(ch, "kind") == "alter_column_default"]


def test_ac_diff_028_raw_sql_defaults_compared_as_expressions():
    pg = _pg()
    cs = diff_engine.diff(
        _desired_manifest(), _catalog_manifest(pg), pg, {"entity.shop.t": {}}
    )
    changes = _default_changes(cs)
    by_col = {field(ch, "column"): ch for ch in changes}
    assert len(changes) == 3, [
        (field(ch, "column"), field(ch, "detail")) for ch in changes
    ]
    assert set(by_col) == {"c", "f", "g"}
    assert dict(field(by_col["c"], "detail")) == {
        "from": "lower('X'::text)", "to": "lower('X')", "sql": True,
    }
    assert dict(field(by_col["f"], "detail")) == {
        "from": "(5 / 2)", "to": "'5'::numeric / 2", "sql": True,
    }
    assert dict(field(by_col["g"], "detail")) == {
        "from": "'a'::text", "to": "'a'", "sql": True,
    }


def test_ac_diff_028_falls_back_to_default_when_printed_is_none():
    pg = _pg()
    cs = diff_engine.diff(
        _desired_manifest(),
        _catalog_manifest(pg, with_printed=False),
        pg,
        {"entity.shop.t": {}},
    )
    e_changes = [ch for ch in _default_changes(cs) if field(ch, "column") == "e"]
    assert e_changes == [], [field(ch, "detail") for ch in e_changes]