# hotdocs-criterion: sha256:80db40409864bde106427310f1d4a6513a3845bf932702829f7cbcaf305feaaf
import importlib.util
import sys
from pathlib import Path

import pytest

import migration_planner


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
    starts = []
    try:
        starts.append(Path(migration_planner.__file__).resolve())
    except Exception:
        pass
    starts.append(Path(__file__).resolve())
    starts.append(Path.cwd().resolve())
    for start in starts:
        for p in [start] + list(start.parents):
            if p.name == "gen" and p.is_dir() and p not in seen:
                seen.append(p)
            g = p / "gen"
            if g.is_dir() and g not in seen:
                seen.append(g)
    return seen


_CACHE = {}


def _dependency(slug):
    if slug in _CACHE:
        return _CACHE[slug]
    module_name = slug.replace("-", "_")
    existing = sys.modules.get(module_name)
    if existing is not None and getattr(existing, "__file__", None):
        _CACHE[slug] = existing
        return existing
    for gen in _candidate_gen_dirs():
        base = gen / slug
        flat = base / (module_name + ".py")
        pkg = base / module_name / "__init__.py"
        path = flat if flat.is_file() else (pkg if pkg.is_file() else None)
        if path is not None:
            mod = load_module(str(path), module_name)
            _CACHE[slug] = mod
            return mod
    pytest.fail("cannot locate dependency " + slug)


def _ext_sql(name, schema):
    return ["CREATE EXTENSION IF NOT EXISTS " + name + (" SCHEMA " + schema if schema else "")]


def _dialect_classes():
    if "classes" in _CACHE:
        return _CACHE["classes"]
    dialect_core = _dependency("dialect-core")

    class Pg(dialect_core.BaseDialect):
        name = "postgres"

        def __init__(self, **kwargs):
            super().__init__(**kwargs)
            try:
                self.name = "postgres"
            except Exception:
                pass
            try:
                self.capabilities.indexes = True
            except Exception:
                pass

        def create_extension(self, name, schema):
            return _ext_sql(name, schema)

        def fold_identifier(self, name):
            return name.lower()

    class Duck(dialect_core.BaseDialect):
        name = "duckdb"

        def __init__(self, **kwargs):
            super().__init__(**kwargs)
            try:
                self.name = "duckdb"
            except Exception:
                pass

        def create_extension(self, name, schema):
            return _ext_sql(name, schema)

    _CACHE["classes"] = (Pg, Duck)
    return Pg, Duck


def _entity(mt, name, schema):
    return mt.Node(
        unique_id="entity.shop." + name,
        resource_type="entity",
        package="shop",
        name=name,
        database=None,
        schema=schema,
        columns=[mt.Column(name="id", type="integer")],
        original_file_path="models/" + name + ".yml",
    )


def _manifest():
    mt = _dependency("manifest-types")
    nodes = {}
    for name, schema in (("a", "public"), ("b", "Sales"), ("c", "fresh")):
        n = _entity(mt, name, schema)
        nodes[n.unique_id] = n
    return mt.Manifest(
        metadata=mt.new_metadata(),
        project_name="shop",
        target_name="dev",
        adapter_type="postgres",
        defaults={"enforcement": "auto", "strict_constraints": False},
        nodes=nodes,
        api=None,
        platform={"postgres": {"extensions": [
            {"name": "pg_trgm", "schema": "ext"},
            {"name": "citext", "schema": "newext"},
        ]}},
    )


def _catalog(platform):
    mt = _dependency("manifest-types")
    return mt.Manifest(
        metadata=mt.new_metadata(),
        project_name=None,
        target_name="dev",
        adapter_type="postgres",
        defaults={"enforcement": "auto", "strict_constraints": False},
        nodes={},
        api=None,
        platform=platform,
    )


def _online():
    return {"postgres": {"extensions": [], "opclasses": [], "schemas": ["public", "sales", "ext"]}}


TRGM = "create extension pg_trgm in schema ext"
CITEXT = "create extension citext in schema newext"


def _steps(p):
    return list(field(p, "steps"))


def _schema_keys(steps):
    return [field(s, "relation_key") for s in steps if field(s, "kind") == "create_schema"]


def _sql_of(steps, description):
    return [field(s, "sql") for s in steps if field(s, "description") == description]


def test_existing_schemas_skip_create_schema_on_postgres():
    Pg, _ = _dialect_classes()
    steps = _steps(migration_planner.plan(_manifest(), _catalog(_online()), Pg()))
    assert _schema_keys(steps) == ["fresh"]
    assert _sql_of(steps, TRGM) == ["CREATE EXTENSION IF NOT EXISTS pg_trgm SCHEMA ext"]
    expected_citext = list(Pg().create_schema("newext")) + [
        "CREATE EXTENSION IF NOT EXISTS citext SCHEMA newext"
    ]
    assert _sql_of(steps, CITEXT) == expected_citext


def test_offline_catalog_keeps_every_create_schema():
    Pg, _ = _dialect_classes()
    steps = _steps(migration_planner.plan(_manifest(), _catalog(None), Pg()))
    assert sorted(_schema_keys(steps)) == sorted(["public", "Sales", "fresh"])
    trgm = _sql_of(steps, TRGM)
    assert trgm, "no step described " + repr(TRGM)
    assert trgm[0] == Pg().create_schema("ext")[0]


def test_non_postgres_dialect_keeps_every_create_schema():
    _, Duck = _dialect_classes()
    steps = _steps(migration_planner.plan(_manifest(), _catalog(_online()), Duck()))
    assert sorted(_schema_keys(steps)) == sorted(["public", "Sales", "fresh"])