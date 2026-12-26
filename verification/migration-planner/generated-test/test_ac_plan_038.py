# hotdocs-criterion: sha256:4cfccaa9f05053dc7cdcd0344283eff9241f4ccde7516943a963633dac513c27
import dataclasses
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


def _dep_path(slug):
    module_name = slug.replace("-", "_")
    starts = []
    try:
        starts.append(Path(migration_planner.__file__).resolve())
    except Exception:
        pass
    starts.append(Path(__file__).resolve())
    starts.append(Path(os.getcwd()).resolve() / "x")
    for start in starts:
        for parent in start.parents:
            candidates = []
            if parent.name == "gen":
                candidates.append(parent / slug)
            candidates.append(parent / "gen" / slug)
            for base in candidates:
                flat = base / (module_name + ".py")
                if flat.is_file():
                    return flat
                pkg = base / module_name / "__init__.py"
                if pkg.is_file():
                    return pkg
    raise AssertionError("cannot locate dependency " + slug)


_DEPS = {}


def _load_dep(slug):
    if slug in _DEPS:
        return _DEPS[slug]
    module_name = slug.replace("-", "_")
    path = _dep_path(slug)
    existing = sys.modules.get(module_name)
    if existing is not None:
        f = getattr(existing, "__file__", None)
        if f and os.path.realpath(f) == os.path.realpath(str(path)):
            _DEPS[slug] = existing
            return existing
    mod = load_module(str(path), module_name)
    _DEPS[slug] = mod
    return mod


def _create_extension(self, name, schema):
    return ["CREATE EXTENSION IF NOT EXISTS " + name + (" SCHEMA " + schema if schema else "")]


def _fold_identifier(self, name):
    return name.lower()


_CLASSES = {}


def _dialect_class(dname):
    if dname in _CLASSES:
        return _CLASSES[dname]
    dialect_core = _load_dep("dialect-core")
    base = dialect_core.BaseDialect

    def __init__(self, **kwargs):
        base.__init__(self, **kwargs)
        self.name = dname
        caps = self.capabilities
        if dataclasses.is_dataclass(caps):
            caps = dataclasses.replace(caps)
        caps.indexes = True
        self.capabilities = caps

    cls = type(
        "Pg" if dname == "postgres" else "Duck",
        (base,),
        {
            "name": dname,
            "__init__": __init__,
            "create_extension": _create_extension,
            "fold_identifier": _fold_identifier,
        },
    )
    _CLASSES[dname] = cls
    return cls


METADATA = {
    "dmt_schema_version": 1,
    "dmt_version": "0.0.0",
    "generated_at": "2026-11-16T10:00:00Z",
    "invocation_id": "test",
}


def _column(name):
    return {
        "name": name, "type": "integer", "nullable": False, "default": None,
        "identity": False, "description": "", "classification": None, "tags": [],
        "accepted_values": None, "meta": {}, "renamed_from": None,
    }


def _node(name, schema):
    return {
        "unique_id": "entity.shop." + name, "resource_type": "entity", "package": "shop",
        "name": name, "database": None, "schema": schema, "source_name": None,
        "description": "", "subject_area": None, "tags": [], "owner": None, "meta": {},
        "columns": [_column("id")], "primary_key": None, "unique_keys": [],
        "foreign_keys": [], "checks": [], "indexes": [], "physical": {}, "grants": [],
        "renamed_from": None, "original_file_path": "models/" + name + ".yml",
    }


def _manifest():
    manifest_types = _load_dep("manifest-types")
    nodes = {}
    for name, schema in (("a", "public"), ("b", "Sales"), ("c", "fresh")):
        n = _node(name, schema)
        nodes[n["unique_id"]] = n
    return manifest_types.manifest_from_dict({
        "metadata": dict(METADATA),
        "project_name": "shop", "target_name": "dev", "adapter_type": "postgres",
        "defaults": {"enforcement": "auto", "strict_constraints": False},
        "nodes": nodes,
        "platform": {"postgres": {"extensions": [
            {"name": "pg_trgm", "schema": "ext"},
            {"name": "citext", "schema": "newext"},
        ]}},
    })


def _catalog(platform):
    manifest_types = _load_dep("manifest-types")
    d = {
        "metadata": dict(METADATA),
        "project_name": None, "target_name": "dev", "adapter_type": "postgres",
        "defaults": {"enforcement": "auto", "strict_constraints": False},
        "nodes": {},
    }
    if platform is not None:
        d["platform"] = platform
    return manifest_types.manifest_from_dict(d)


def _first_platform():
    return {"postgres": {"extensions": [], "opclasses": [],
                         "schemas": ["public", "sales", "ext"]}}


def _sql_list(step):
    sql = field(step, "sql")
    if isinstance(sql, str):
        return [sql]
    return list(sql)


def _schema_steps(p):
    return [field(s, "relation_key") for s in field(p, "steps")
            if field(s, "kind") == "create_schema"]


def _extension_sql(p, ext_name):
    marker = "CREATE EXTENSION IF NOT EXISTS " + ext_name
    steps = field(p, "steps")
    target = None
    for s in steps:
        if any(stmt.startswith(marker + " ") or stmt == marker for stmt in _sql_list(s)):
            target = s
            break
    assert target is not None, "no step creates extension " + ext_name
    for g in migration_planner.group_steps(steps):
        g_steps = field(g, "steps")
        if any(gs is target for gs in g_steps):
            out = []
            for gs in g_steps:
                out.extend(_sql_list(gs))
            return out
    return _sql_list(target)


def test_existing_schemas_skip_create_schema_on_postgres():
    Pg = _dialect_class("postgres")
    dialect = Pg()
    p = migration_planner.plan(_manifest(), _catalog(_first_platform()), dialect)

    assert _schema_steps(p) == ["fresh"]
    assert _extension_sql(p, "pg_trgm") == ["CREATE EXTENSION IF NOT EXISTS pg_trgm SCHEMA ext"]
    assert _extension_sql(p, "citext") == (
        list(Pg().create_schema("newext"))
        + ["CREATE EXTENSION IF NOT EXISTS citext SCHEMA newext"]
    )


def test_offline_catalog_keeps_every_create_schema():
    Pg = _dialect_class("postgres")
    dialect = Pg()
    p = migration_planner.plan(_manifest(), _catalog(None), dialect)

    assert sorted(_schema_steps(p)) == sorted(["public", "Sales", "fresh"])
    expected_prefix = list(Pg().create_schema("ext"))
    sql = _extension_sql(p, "pg_trgm")
    assert sql[:len(expected_prefix)] == expected_prefix


def test_other_dialect_keeps_every_create_schema():
    Duck = _dialect_class("duckdb")
    dialect = Duck()
    p = migration_planner.plan(_manifest(), _catalog(_first_platform()), dialect)

    assert sorted(_schema_steps(p)) == sorted(["public", "Sales", "fresh"])