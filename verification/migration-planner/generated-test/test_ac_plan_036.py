# hotdocs-criterion: sha256:ec869ae5097974a84902310930e110f57e7eed02cf90d24d2bb5e0d317fac80b
import dataclasses
import importlib.util
import os
import sys
import types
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


def _is_dc(mod):
    return isinstance(mod, types.ModuleType) and hasattr(mod, "BaseDialect") and hasattr(mod, "resolve_enforcement")


def _is_mt(mod):
    return isinstance(mod, types.ModuleType) and hasattr(mod, "manifest_from_dict") and hasattr(mod, "new_metadata")


def _scan_globals(mod, pred):
    if mod is None:
        return None
    try:
        values = list(vars(mod).values())
    except TypeError:
        return None
    for v in values:
        if pred(v):
            return v
    return None


def _scan_sys_modules(pred, preferred):
    m = sys.modules.get(preferred)
    if pred(m):
        return m
    for v in list(sys.modules.values()):
        if pred(v):
            return v
    return None


def _module_file(base, module_name):
    flat = base / (module_name + ".py")
    if flat.is_file():
        return flat
    pkg = base / module_name / "__init__.py"
    if pkg.is_file():
        return pkg
    return None


def _candidate_roots():
    roots = []
    try:
        mp = Path(migration_planner.__file__).resolve()
        roots.extend(mp.parents)
    except Exception:
        pass
    cwd = Path.cwd().resolve()
    roots.append(cwd)
    roots.extend(cwd.parents)
    for entry in sys.path:
        try:
            p = Path(entry or ".").resolve()
        except Exception:
            continue
        roots.append(p)
        roots.extend(list(p.parents)[:3])
    seen = []
    for r in roots:
        if r not in seen:
            seen.append(r)
    return seen


def _find_dep_file(slug):
    module_name = slug.replace("-", "_")
    roots = _candidate_roots()
    for r in roots:
        for base in (r / slug, r / "gen" / slug):
            f = _module_file(base, module_name)
            if f is not None:
                return f
    # bounded glob search below each root
    for r in roots[:8]:
        for pattern in ("*/" + slug, "*/*/" + slug):
            try:
                for base in r.glob(pattern):
                    f = _module_file(base, module_name)
                    if f is not None:
                        return f
            except OSError:
                continue
    return None


def _load_by_file(slug):
    module_name = slug.replace("-", "_")
    path = _find_dep_file(slug)
    if path is None:
        return None
    existing = sys.modules.get(module_name)
    if existing is not None and getattr(existing, "__file__", None):
        try:
            if Path(existing.__file__).resolve() == path.resolve():
                return existing
        except OSError:
            pass
    return load_module(str(path), module_name)


@pytest.fixture(scope="module")
def deps():
    dc = _scan_globals(migration_planner, _is_dc) or _scan_sys_modules(_is_dc, "dialect_core")
    mt = _scan_globals(migration_planner, _is_mt) or _scan_sys_modules(_is_mt, "manifest_types")
    if dc is None:
        dc = _load_by_file("dialect-core")
    if mt is None and dc is not None:
        mt = _scan_globals(dc, _is_mt)
    if mt is None:
        mt = _scan_sys_modules(_is_mt, "manifest_types")
    if mt is None:
        mt = _load_by_file("manifest-types")
    assert dc is not None, "could not locate dialect-core"
    assert mt is not None, "could not locate manifest-types"
    return mt, dc


UID = "entity.shop.t"
SUFFIX = " (declared in dmt_project.yml, so created whatever --select selects)"
DECLARED = [
    {"name": "pg_trgm", "schema": "ext"},
    {"name": "citext", "schema": None},
    {"name": "btree_gin", "schema": "a"},
]


def _named_dialect(dialect_core, dialect_name, with_extension):
    class Named(dialect_core.BaseDialect):
        def __init__(self, *args, **kwargs):
            super().__init__(*args, **kwargs)
            self.name = dialect_name
            caps = self.capabilities
            if dataclasses.is_dataclass(caps):
                self.capabilities = dataclasses.replace(caps, dialect=dialect_name, indexes=True)

    if with_extension:
        def create_extension(self, name, schema):
            return ["CREATE EXTENSION IF NOT EXISTS " + name + (" SCHEMA " + schema if schema else "")]

        Named.create_extension = create_extension
    Named.__name__ = "Pg" if dialect_name == "postgres" else "Duck"
    return Named()


def _column(name, type_text, nullable):
    return {
        "name": name, "type": type_text, "nullable": nullable, "default": None,
        "identity": False, "description": "", "classification": None, "tags": [],
        "accepted_values": None, "meta": {}, "renamed_from": None,
    }


def _entity(indexes):
    return {
        "unique_id": UID, "resource_type": "entity", "package": "shop",
        "name": "t", "database": None, "schema": "core", "source_name": None,
        "description": "", "subject_area": None, "tags": [], "owner": None, "meta": {},
        "columns": [_column("id", "integer", False), _column("l", "string", True)],
        "primary_key": None, "unique_keys": [], "foreign_keys": [],
        "checks": [], "indexes": indexes, "physical": {}, "grants": [], "renamed_from": None,
        "original_file_path": "models/t.yml",
    }


def _manifest(mt, adapter, indexes):
    return mt.manifest_from_dict({
        "metadata": mt.new_metadata(),
        "project_name": "shop", "target_name": "dev", "adapter_type": adapter,
        "defaults": {"enforcement": "auto", "strict_constraints": False},
        "nodes": {UID: _entity(indexes)},
        "platform": {"postgres": {"extensions": [dict(e) for e in DECLARED]}},
    })


def _catalog(mt, adapter, platform):
    d = {
        "metadata": mt.new_metadata(),
        "project_name": None, "target_name": "dev", "adapter_type": adapter,
        "defaults": {"enforcement": "auto", "strict_constraints": False},
        "nodes": {},
    }
    if platform is not None:
        d["platform"] = platform
    return mt.manifest_from_dict(d)


def _pg_catalog(mt):
    return _catalog(mt, "postgres", {"postgres": {
        "extensions": [{"name": "citext", "schema": "public"},
                       {"name": "btree_gin", "schema": "public"}],
        "opclasses": [],
    }})


def _sql_text(step):
    sql = field(step, "sql")
    if isinstance(sql, (list, tuple)):
        return "\n".join(sql)
    return sql or ""


def _check_no_other_extensions(steps):
    for s in steps:
        if field(s, "kind") == "create_extension":
            text = (_sql_text(s) + " " + field(s, "description")).lower()
            assert "citext" not in text and "btree_gin" not in text
        assert "citext" not in _sql_text(s).lower()
        assert "btree_gin" not in _sql_text(s).lower()
    ext_steps = [s for s in steps if field(s, "kind") == "create_extension"]
    assert len(ext_steps) == 1


def test_ac_plan_036_postgres_extensions(deps):
    mt, dc = deps
    p = migration_planner.plan(_manifest(mt, "postgres", []), _pg_catalog(mt),
                               _named_dialect(dc, "postgres", True))
    steps = list(field(p, "steps"))
    assert steps
    first = steps[0]
    assert field(first, "kind") == "create_extension"
    assert field(first, "description") == "create extension pg_trgm in schema ext"
    assert _sql_text(first) == "CREATE EXTENSION IF NOT EXISTS pg_trgm SCHEMA ext"
    assert field(first, "classification") == "additive"
    assert field(first, "unique_id") is None
    assert field(first, "relation_key") is None
    kinds = [field(s, "kind") for s in steps]
    assert "create_schema" in kinds
    assert kinds.index("create_extension") < kinds.index("create_schema")
    _check_no_other_extensions(steps)
    warnings = list(field(p, "warnings"))
    assert "extension btree_gin is installed in schema public, not a; dmt doesn't move it" in warnings

    ps = migration_planner.plan(_manifest(mt, "postgres", []), _pg_catalog(mt),
                                _named_dialect(dc, "postgres", True), select=[UID])
    ssteps = list(field(ps, "steps"))
    assert ssteps
    sfirst = ssteps[0]
    assert field(sfirst, "kind") == "create_extension"
    assert _sql_text(sfirst) == "CREATE EXTENSION IF NOT EXISTS pg_trgm SCHEMA ext"
    desc = field(sfirst, "description")
    assert desc.endswith(SUFFIX)
    assert desc == "create extension pg_trgm in schema ext" + SUFFIX
    _check_no_other_extensions(ssteps)


def test_ac_plan_036_duckdb_ignores_postgres_options(deps):
    mt, dc = deps
    index = {"name": "ix_l", "columns": ["l"], "unique": False,
             "postgres": {"method": "gin", "opclass": [None]}}
    m = _manifest(mt, "duckdb", [index])
    p = migration_planner.plan(m, _catalog(mt, "duckdb", None), _named_dialect(dc, "duckdb", False))
    steps = list(field(p, "steps"))
    assert all(field(s, "kind") != "create_extension" for s in steps)
    index_sql = []
    for s in steps:
        sql = field(s, "sql")
        stmts = list(sql) if isinstance(sql, (list, tuple)) else [sql or ""]
        for stmt in stmts:
            if "INDEX" in stmt.upper() and "ix_l" in stmt:
                index_sql.append(stmt)
    assert index_sql, "no create_index statement for ix_l"
    for stmt in index_sql:
        assert "USING" not in stmt.upper()
    warnings = list(field(p, "warnings"))
    assert "extensions in dmt_project.yml are used only on PostgreSQL" in warnings
    assert warnings.count("extensions in dmt_project.yml are used only on PostgreSQL") == 1
    assert "index ix_l of core.t: its postgres options are not used on duckdb" in warnings