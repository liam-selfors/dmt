# hotdocs-criterion: sha256:f0837790e683ea75047b9460dbc6b60ff270d1bf6cbe08c536c67b977df3ecd9
import dataclasses
import importlib.util
import os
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


def gen_dirs():
    out = []
    try:
        here = Path(migration_planner.__file__).resolve()
        for p in here.parents:
            if p.name == "gen":
                out.append(p)
                break
    except Exception:
        pass
    for p in [Path.cwd() / "gen", Path(__file__).resolve().parent / "gen"]:
        if p.is_dir() and p not in out:
            out.append(p)
    for p in Path(__file__).resolve().parents:
        if (p / "gen").is_dir() and (p / "gen") not in out:
            out.append(p / "gen")
    return out


def load_dep(slug):
    module_name = slug.replace("-", "_")
    existing = sys.modules.get(module_name)
    if existing is not None and getattr(existing, "__file__", None):
        return existing
    for gen in gen_dirs():
        base = gen / slug
        flat = base / (module_name + ".py")
        pkg = base / module_name / "__init__.py"
        path = flat if flat.is_file() else pkg
        if path.is_file():
            existing = sys.modules.get(module_name)
            if existing is not None:
                existing_file = getattr(existing, "__file__", None)
                if existing_file and os.path.realpath(existing_file) == os.path.realpath(str(path)):
                    return existing
            return load_module(str(path), module_name)
    raise RuntimeError("dependency " + slug + " not found")


UID = "entity.shop.t"
SUFFIX = " (declared in dmt_project.yml, so created whatever --select selects)"

_CACHE = {}


def deps():
    if not _CACHE:
        _CACHE["dc"] = load_dep("dialect-core")
        _CACHE["mt"] = load_dep("manifest-types")
    return _CACHE["dc"], _CACHE["mt"]


def _set_caps(obj):
    caps = obj.capabilities
    try:
        caps = dataclasses.replace(caps, indexes=True)
    except Exception:
        try:
            caps.indexes = True
        except Exception:
            pass
    try:
        obj.capabilities = caps
    except Exception:
        pass


def make_pg():
    dc, _ = deps()

    class Pg(dc.BaseDialect):
        name = "postgres"

        def __init__(self, *args, **kwargs):
            super().__init__(*args, **kwargs)
            try:
                self.name = "postgres"
            except Exception:
                pass
            _set_caps(self)

        def create_extension(self, name, schema):
            return ["CREATE EXTENSION IF NOT EXISTS " + name + (" SCHEMA " + schema if schema else "")]

    return Pg()


def make_duck():
    dc, _ = deps()

    class Duck(dc.BaseDialect):
        name = "duckdb"

        def __init__(self, *args, **kwargs):
            super().__init__(*args, **kwargs)
            try:
                self.name = "duckdb"
            except Exception:
                pass
            _set_caps(self)

    return Duck()


def declared_platform():
    return {"postgres": {"extensions": [
        {"name": "pg_trgm", "schema": "ext"},
        {"name": "citext", "schema": None},
        {"name": "btree_gin", "schema": "a"},
    ]}}


def make_manifest(adapter_type, indexes=None):
    _, mt = deps()
    node = mt.Node(
        unique_id=UID,
        resource_type="entity",
        package="shop",
        name="t",
        database=None,
        schema="core",
        columns=[mt.Column(name="id", type="integer", nullable=False)],
        indexes=list(indexes or []),
        original_file_path="models/t.yml",
    )
    return mt.Manifest(
        metadata=mt.new_metadata(),
        project_name="shop",
        target_name="dev",
        adapter_type=adapter_type,
        defaults={"enforcement": "auto", "strict_constraints": False},
        nodes={UID: node},
        platform=declared_platform(),
    )


def make_catalog(adapter_type, platform):
    _, mt = deps()
    return mt.Manifest(
        metadata=mt.new_metadata(),
        project_name=None,
        target_name="dev",
        adapter_type=adapter_type,
        defaults={"enforcement": "auto", "strict_constraints": False},
        nodes={},
        platform=platform,
    )


def pg_catalog():
    return make_catalog("postgres", {"postgres": {
        "extensions": [
            {"name": "citext", "schema": "public"},
            {"name": "btree_gin", "schema": "public"},
        ],
        "opclasses": [],
    }})


def statements(step):
    sql = field(step, "sql")
    if sql is None:
        return []
    if isinstance(sql, str):
        return [sql]
    return list(sql)


def leading_extension_steps(steps):
    out = []
    for s in steps:
        if field(s, "kind") != "create_extension":
            break
        out.append(s)
    return out


def check_extension_steps(p, with_select):
    steps = list(field(p, "steps"))
    assert steps, "plan has no steps"
    assert field(steps[0], "kind") == "create_extension"
    ext_steps = leading_extension_steps(steps)
    base_desc = "create extension pg_trgm in schema ext"
    sql = []
    for s in ext_steps:
        desc = field(s, "description")
        if with_select:
            assert desc == base_desc + SUFFIX, desc
            assert desc.endswith(SUFFIX)
        else:
            assert desc == base_desc, desc
        assert field(s, "classification") == "additive"
        assert field(s, "unique_id") is None
        assert field(s, "relation_key") is None
        sql.extend(statements(s))
    expected = list(make_pg().create_schema("ext")) + ["CREATE EXTENSION IF NOT EXISTS pg_trgm SCHEMA ext"]
    assert sql == expected, sql

    rest = steps[len(ext_steps):]
    assert all(field(s, "kind") != "create_extension" for s in rest)
    schema_positions = [i for i, s in enumerate(steps) if field(s, "kind") == "create_schema"]
    assert schema_positions, "expected a create_schema step"
    assert min(schema_positions) >= len(ext_steps)

    for s in steps:
        text = " ".join(statements(s)).lower() + " " + str(field(s, "description")).lower()
        assert "citext" not in text, s
        assert "btree_gin" not in text, s


def test_postgres_extensions_created_first_and_warnings():
    p = migration_planner.plan(make_manifest("postgres"), pg_catalog(), make_pg())
    check_extension_steps(p, with_select=False)
    warnings = list(field(p, "warnings"))
    assert "extension btree_gin is installed in schema public, not a; dmt doesn't move it" in warnings, warnings


def test_postgres_extensions_with_select():
    p = migration_planner.plan(make_manifest("postgres"), pg_catalog(), make_pg(), select=[UID])
    check_extension_steps(p, with_select=True)


def test_non_postgres_dialect_ignores_extensions_and_index_options():
    _, mt = deps()
    ix = mt.Index(
        name="ix_l", columns=["id"], unique=False,
        postgres={"method": "gin", "opclass": [None]},
    )
    manifest = make_manifest("duckdb", indexes=[ix])
    catalog = make_catalog("duckdb", None)
    p = migration_planner.plan(manifest, catalog, make_duck())
    steps = list(field(p, "steps"))
    assert all(field(s, "kind") != "create_extension" for s in steps)

    index_sql = []
    for s in steps:
        for stmt in statements(s):
            if "INDEX" in stmt.upper() and "ix_l" in stmt:
                index_sql.append(stmt)
    assert index_sql, "expected the create_index SQL for ix_l"
    for stmt in index_sql:
        assert "USING" not in stmt.upper(), stmt

    warnings = list(field(p, "warnings"))
    assert "extensions in dmt_project.yml are used only on PostgreSQL" in warnings, warnings
    assert "index ix_l of core.t: its postgres options are not used on duckdb" in warnings, warnings