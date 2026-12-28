# hotdocs-criterion: sha256:a5ac5c930b5c60e2c4f9f44835ddbb5c8939eaf7fb2f5626ba59e22a0233b9db
import dataclasses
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


def _gen_dirs():
    seen = []
    starts = [Path(migration_planner.__file__).resolve(), Path.cwd().resolve()]
    for start in starts:
        for p in [start] + list(start.parents):
            if p.name == "gen" and p not in seen:
                seen.append(p)
            cand = p / "gen"
            if cand.is_dir() and cand not in seen:
                seen.append(cand)
    return seen


def _dep(slug):
    module_name = slug.replace("-", "_")
    existing = sys.modules.get(module_name)
    if existing is not None and getattr(existing, "__file__", None):
        return existing
    for gen in _gen_dirs():
        base = gen / slug
        flat = base / (module_name + ".py")
        pkg = base / module_name / "__init__.py"
        if flat.is_file():
            return load_module(str(flat), module_name)
        if pkg.is_file():
            return load_module(str(pkg), module_name)
    raise RuntimeError("cannot locate dependency " + slug)


_CACHE = {}


def _deps():
    if "deps" not in _CACHE:
        _CACHE["deps"] = (_dep("manifest-types"), _dep("dialect-core"))
    return _CACHE["deps"]


def _base_caps(BaseDialect):
    caps = getattr(BaseDialect, "capabilities", None)
    if caps is None or isinstance(caps, property) or not dataclasses.is_dataclass(caps):
        caps = BaseDialect().capabilities
    return caps


def _dialect_classes():
    if "classes" in _CACHE:
        return _CACHE["classes"]
    _, dialect_core = _deps()
    BaseDialect = dialect_core.BaseDialect
    base_caps = _base_caps(BaseDialect)
    pg_caps = dataclasses.replace(base_caps, dialect="postgres", indexes=True)
    duck_caps = dataclasses.replace(base_caps, dialect="duckdb")

    class Pg(BaseDialect):
        name = "postgres"
        variant = None
        capabilities = pg_caps

        def __init__(self, *, quoting=False):
            super().__init__(quoting=quoting)
            try:
                self.name = "postgres"
                self.variant = None
                self.capabilities = pg_caps
            except AttributeError:
                pass

        def fold_identifier(self, name):
            return name.lower()

        def create_extension(self, name, schema):
            return ["CREATE EXTENSION IF NOT EXISTS " + name + (" SCHEMA " + schema if schema else "")]

        def create_index(self, n, i):
            pg = field(i, "postgres")
            opclasses = []
            if pg:
                opclasses = field(pg, "opclass") or []
            cols = []
            for pos, c in enumerate(field(i, "columns")):
                text = self.quote_identifier(c)
                if pos < len(opclasses) and opclasses[pos]:
                    text = text + " " + opclasses[pos]
                cols.append(text)
            unique = "UNIQUE " if field(i, "unique") else ""
            return [
                "CREATE " + unique + "INDEX " + self.quote_identifier(field(i, "name"))
                + " ON " + self.relation(n) + " (" + ", ".join(cols) + ")"
            ]

    class DuckBase(BaseDialect):
        name = "duckdb"
        variant = None
        capabilities = duck_caps

        def __init__(self, *, quoting=False):
            super().__init__(quoting=quoting)
            try:
                self.name = "duckdb"
                self.variant = None
                self.capabilities = duck_caps
            except AttributeError:
                pass

    _CACHE["classes"] = (Pg, DuckBase)
    return Pg, DuckBase


def _entity(name, schema):
    manifest_types, _ = _deps()
    return manifest_types.Node(
        unique_id="entity.shop." + name,
        resource_type="entity",
        package="shop",
        name=name,
        database=None,
        schema=schema,
        columns=[manifest_types.Column(name="id", type="integer")],
        original_file_path="models/" + name + ".yml",
    )


def _manifest():
    manifest_types, _ = _deps()
    nodes = {}
    for name, schema in (("a", "public"), ("b", "Sales"), ("c", "fresh")):
        n = _entity(name, schema)
        nodes[n.unique_id] = n
    return manifest_types.Manifest(
        metadata=manifest_types.new_metadata(),
        project_name="shop",
        target_name="dev",
        adapter_type="postgres",
        defaults={"enforcement": "auto", "strict_constraints": False},
        nodes=nodes,
        platform={
            "postgres": {
                "extensions": [
                    {"name": "pg_trgm", "schema": "ext"},
                    {"name": "citext", "schema": "newext"},
                ]
            }
        },
    )


def _catalog(platform):
    manifest_types, _ = _deps()
    return manifest_types.Manifest(
        metadata=manifest_types.new_metadata(),
        project_name=None,
        target_name="dev",
        adapter_type="postgres",
        defaults={"enforcement": "auto", "strict_constraints": False},
        nodes={},
        platform=platform,
    )


def _first_platform():
    return {
        "postgres": {"extensions": [], "opclasses": [], "schemas": ["public", "sales", "ext"]}
    }


def _steps(p):
    return list(field(p, "steps"))


def _schema_keys(steps):
    return [field(s, "relation_key") for s in steps if field(s, "kind") == "create_schema"]


def _described(steps, text):
    return [s for s in steps if field(s, "description") == text]


def test_existing_schemas_are_not_created_on_postgres():
    Pg, _ = _dialect_classes()
    dialect = Pg()
    p = migration_planner.plan(_manifest(), _catalog(_first_platform()), dialect)
    steps = _steps(p)

    assert _schema_keys(steps) == ["fresh"]

    trgm = _described(steps, "create extension pg_trgm in schema ext")
    assert len(trgm) == 1
    assert field(trgm[0], "sql") == "CREATE EXTENSION IF NOT EXISTS pg_trgm SCHEMA ext"

    citext = _described(steps, "create extension citext in schema newext")
    assert len(citext) == 2
    assert field(citext[0], "sql") == Pg().create_schema("newext")[0]
    assert field(citext[1], "sql") == "CREATE EXTENSION IF NOT EXISTS citext SCHEMA newext"


def test_offline_plan_keeps_every_create_schema_step():
    Pg, _ = _dialect_classes()
    dialect = Pg()
    p = migration_planner.plan(_manifest(), _catalog(None), dialect)
    steps = _steps(p)

    assert set(_schema_keys(steps)) == {"public", "Sales", "fresh"}

    trgm = _described(steps, "create extension pg_trgm in schema ext")
    assert len(trgm) >= 1
    assert field(trgm[0], "sql") == Pg().create_schema("ext")[0]


def test_other_dialect_keeps_every_create_schema_step():
    _, DuckBase = _dialect_classes()
    dialect = DuckBase()
    p = migration_planner.plan(_manifest(), _catalog(_first_platform()), dialect)
    steps = _steps(p)

    assert set(_schema_keys(steps)) == {"public", "Sales", "fresh"}