# hotdocs-criterion: sha256:dcf905c3fd8fcc12836ab4b6c8ce6483f0ec99bb2bc30cc00c631d1263212fa0
import copy
import importlib.util
import os
import sys
from pathlib import Path

import migration_planner


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def _gen_dirs():
    dirs = []
    for p in Path(migration_planner.__file__).resolve().parents:
        if p.name == "gen":
            dirs.append(p)
    cwd_gen = Path(os.getcwd()) / "gen"
    if cwd_gen.is_dir():
        dirs.append(cwd_gen)
    return dirs


def _dep_path(slug):
    module_name = slug.replace("-", "_")
    for g in _gen_dirs():
        base = g / slug
        flat = base / (module_name + ".py")
        if flat.is_file():
            return flat
        pkg = base / module_name / "__init__.py"
        if pkg.is_file():
            return pkg
    raise AssertionError("dependency not found: " + slug)


def _load_dep(slug):
    module_name = slug.replace("-", "_")
    existing = sys.modules.get(module_name)
    if existing is not None and getattr(existing, "__file__", None):
        return existing
    path = _dep_path(slug)
    return load_module(str(path), module_name)


_PG_CLASS = []


def _pg_class():
    if _PG_CLASS:
        return _PG_CLASS[0]
    dialect_core = _load_dep("dialect-core")

    class Pg(dialect_core.BaseDialect):
        name = "postgres"
        variant = None

        def __init__(self, *, quoting=False):
            super().__init__(quoting=quoting)
            try:
                self.name = "postgres"
            except Exception:
                pass
            try:
                self.variant = None
            except Exception:
                pass
            caps = copy.deepcopy(self.capabilities)
            if isinstance(caps, dict):
                caps["indexes"] = True
                caps["dialect"] = "postgres"
            else:
                caps.indexes = True
                caps.dialect = "postgres"
            self.capabilities = caps

        def fold_identifier(self, name):
            return name.lower()

        def create_extension(self, name, schema=None, **kwargs):
            sql = "CREATE EXTENSION IF NOT EXISTS " + self.quote_identifier(name)
            if schema:
                sql += " SCHEMA " + self.quote_identifier(schema)
            return [sql]

    _PG_CLASS.append(Pg)
    return Pg


def _make_dialect():
    return _pg_class()(quoting=False)


DECLARED_EXTENSIONS = [
    {"name": "pg_trgm", "schema": "Ext"},
    {"name": "citext", "schema": "Ext"},
    {"name": "hstore", "schema": "EXT"},
]

CATALOG_EXTENSIONS = [
    {"name": "citext", "schema": "Ext"},
    {"name": "hstore", "schema": "ext"},
]


def _entity(mt, name, schema):
    return mt.Node(
        unique_id="entity.shop." + name,
        resource_type="entity",
        package="shop",
        name=name,
        database=None,
        schema=schema,
        columns=[mt.Column(name="id", type="integer", nullable=False)],
        original_file_path="models/" + name + ".yml",
    )


def _manifest():
    mt = _load_dep("manifest-types")
    nodes = {}
    for n in (_entity(mt, "b", "Sales"), _entity(mt, "c", "My Sales")):
        nodes[n.unique_id] = n
    return mt.Manifest(
        metadata=mt.new_metadata(),
        project_name="shop",
        target_name="dev",
        adapter_type="postgres",
        defaults={"enforcement": "auto", "strict_constraints": False},
        nodes=nodes,
        api=None,
        platform={"postgres": {"extensions": copy.deepcopy(DECLARED_EXTENSIONS)}},
    )


def _catalog(schemas):
    mt = _load_dep("manifest-types")
    return mt.Manifest(
        metadata=mt.new_metadata(),
        project_name=None,
        target_name="dev",
        adapter_type="postgres",
        defaults={"enforcement": "auto", "strict_constraints": False},
        nodes={},
        api=None,
        platform={
            "postgres": {
                "extensions": copy.deepcopy(CATALOG_EXTENSIONS),
                "opclasses": [],
                "schemas": list(schemas),
            }
        },
    )


def _steps(p):
    return list(field(p, "steps"))


def _schema_steps(p):
    return [s for s in _steps(p) if field(s, "kind") == "create_schema"]


def _pg_trgm_steps(p):
    return [
        s for s in _steps(p)
        if field(s, "description") == "create extension pg_trgm in schema Ext"
    ]


def test_ac_plan_043_schemas_exist_by_stored_name():
    dialect = _make_dialect()
    p = migration_planner.plan(
        _manifest(), _catalog(["public", "Sales", "My Sales", "Ext"]), dialect
    )

    schema_steps = _schema_steps(p)
    assert len(schema_steps) == 1, [field(s, "description") for s in schema_steps]
    assert field(schema_steps[0], "relation_key") == "Sales"
    assert field(schema_steps[0], "sql") == _make_dialect().create_schema("Sales")[0]

    trgm = _pg_trgm_steps(p)
    assert len(trgm) == 2, [field(s, "sql") for s in trgm]
    assert field(trgm[0], "sql") == _make_dialect().create_schema("Ext")[0]
    second = field(trgm[1], "sql")
    assert second.upper().startswith("CREATE EXTENSION")
    assert "pg_trgm" in second
    assert second.upper().count("CREATE EXTENSION") == 1

    for s in _steps(p):
        desc = field(s, "description") or ""
        sql = field(s, "sql") or ""
        assert "citext" not in desc and "citext" not in sql
        assert "hstore" not in desc and "hstore" not in sql

    warnings = list(field(p, "warnings"))
    assert "extension citext is installed in schema Ext, not Ext; dmt doesn't move it" in warnings
    assert not any("hstore" in w for w in warnings), warnings


def test_ac_plan_043_folded_schemas_exist():
    dialect = _make_dialect()
    p = migration_planner.plan(
        _manifest(), _catalog(["public", "sales", "ext"]), dialect
    )

    schema_steps = _schema_steps(p)
    keys = [field(s, "relation_key") for s in schema_steps]
    assert "Sales" not in keys
    assert keys.count("My Sales") == 1
    my_sales = [s for s in schema_steps if field(s, "relation_key") == "My Sales"][0]
    assert field(my_sales, "sql") == _make_dialect().create_schema("My Sales")[0]
    assert len(schema_steps) == 1, keys

    trgm = _pg_trgm_steps(p)
    assert len(trgm) == 1, [field(s, "sql") for s in trgm]
    sql = field(trgm[0], "sql")
    assert sql.upper().startswith("CREATE EXTENSION")
    assert "pg_trgm" in sql