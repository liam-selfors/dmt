# hotdocs-criterion: sha256:38d5af9d3fc8d4789c9fcc5005a345d0687aac0f66c842332f7c57c66ed9b261
import importlib.util
import os
import sys
from pathlib import Path

import diff_engine


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def _candidate_gen_dirs():
    seen = []
    starts = []
    try:
        starts.append(Path(diff_engine.__file__).resolve())
    except Exception:
        pass
    starts.append(Path.cwd().resolve())
    for start in starts:
        chain = [start] + list(start.parents)
        for p in chain:
            if p.name == "gen" and p not in seen:
                seen.append(p)
            g = p / "gen"
            if g.is_dir() and g not in seen:
                seen.append(g)
    return seen


def load_dependency(slug, required_attr):
    module_name = slug.replace("-", "_")
    existing = sys.modules.get(module_name)
    if existing is not None and hasattr(existing, required_attr):
        return existing
    for gen in _candidate_gen_dirs():
        base = gen / slug
        flat = base / (module_name + ".py")
        pkg = base / module_name / "__init__.py"
        path = flat if flat.is_file() else pkg
        if not path.is_file():
            continue
        existing = sys.modules.get(module_name)
        if existing is not None:
            existing_file = getattr(existing, "__file__", None)
            if existing_file and os.path.realpath(existing_file) == os.path.realpath(str(path)):
                return existing
        return load_module(str(path), module_name)
    raise AssertionError("could not locate dependency " + slug)


CATALOG_DEFAULTS = [
    "0",
    "'-3'",
    "1.50",
    "0.0000001",
    "'1000'",
    "99999999999999999999999999999999999999",
    "0.3",
    "'10'",
]

DESIRED_DEFAULTS = [
    "0",
    "-3",
    "1.5",
    "1e-7",
    "1E+3",
    "99999999999999999999999999999999999999",
    "0.30000000000000004",
    "'10'",
]

COLUMN_NAMES = ["c1", "c2", "c3", "c4", "c5", "c6", "c7", "c8"]


def _desired_manifest(mt):
    columns = [
        mt.Column(name=n, type="integer", nullable=True, default=d, identity=False,
                  description="", default_sql=False)
        for n, d in zip(COLUMN_NAMES, DESIRED_DEFAULTS)
    ]
    node = mt.Node(
        unique_id="entity.shop.t",
        resource_type="entity",
        package="shop",
        name="t",
        database=None,
        schema="core",
        columns=columns,
        original_file_path="models/t.yml",
    )
    return mt.Manifest(
        metadata=mt.new_metadata(),
        project_name="shop",
        target_name="dev",
        adapter_type="duckdb",
        defaults={"enforcement": "auto", "strict_constraints": False},
        nodes={"entity.shop.t": node},
    )


def _catalog_manifest(mt):
    columns = [
        mt.Column(name=n, type="integer", nullable=True, default=d, identity=False,
                  description="", default_printed=d)
        for n, d in zip(COLUMN_NAMES, CATALOG_DEFAULTS)
    ]
    node = mt.Node(
        unique_id="table.core.t",
        resource_type="table",
        package=None,
        name="t",
        database=None,
        schema="core",
        columns=columns,
        original_file_path=None,
    )
    return mt.Manifest(
        metadata=mt.new_metadata(),
        project_name=None,
        target_name="dev",
        adapter_type="duckdb",
        defaults={"enforcement": "auto", "strict_constraints": False},
        nodes={"table.core.t": node},
    )


def test_ac_diff_029_numeric_defaults_compared_as_decimals():
    mt = load_dependency("manifest-types", "Manifest")
    dc = load_dependency("dialect-core", "BaseDialect")
    dialect = dc.BaseDialect()
    manifest = _desired_manifest(mt)
    catalog = _catalog_manifest(mt)
    modes = {"entity.shop.t": {}}

    result = diff_engine.diff(manifest, catalog, dialect, modes)

    changes = list(field(result, "changes"))
    default_changes = [c for c in changes if field(c, "kind") == "alter_column_default"]
    assert len(default_changes) == 1, [
        (field(c, "kind"), field(c, "column")) for c in changes
    ]
    only = default_changes[0]
    assert field(only, "column") == "c7"
    assert field(only, "relation_key") == "core.t"
    assert field(only, "unique_id") == "entity.shop.t"