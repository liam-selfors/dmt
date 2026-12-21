# hotdocs-criterion: sha256:7cc47f758b35c358b64816a8e525332469213aa127f57561446bb966bbff2052
import importlib.util
import json
import os
import sys
from pathlib import Path

import pytest

import deploy_executor


AUDIT_SCHEMA = "main"
PROJECT = "shop"
TARGET = "dev"


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _module_path_in(gen_dir, slug):
    name = slug.replace("-", "_")
    base = Path(gen_dir) / slug
    flat = base / (name + ".py")
    if flat.is_file():
        return flat
    pkg = base / name / "__init__.py"
    if pkg.is_file():
        return pkg
    return None


def _gen_dirs_above(start, seen):
    start = Path(start).resolve()
    for parent in [start] + list(start.parents):
        if parent.name == "gen" and parent.is_dir() and parent not in seen:
            seen.append(parent)
        g = parent / "gen"
        if g.is_dir() and g not in seen:
            seen.append(g)


def _gen_dirs_from_loaded_modules(seen):
    # Let the component under test load its own dependencies, then find
    # where they came from.
    try:
        nodes = deploy_executor.audit_nodes(AUDIT_SCHEMA)
    except Exception:
        nodes = []
    candidates = []
    for node in nodes or []:
        if not isinstance(node, dict):
            mod = sys.modules.get(type(node).__module__)
            if mod is not None:
                candidates.append(mod)
    for name in ("manifest_types", "migration_planner", "connectors",
                 "dialect_core", "project_config", "dmt_logging"):
        mod = sys.modules.get(name)
        if mod is not None:
            candidates.append(mod)
    for mod in candidates:
        f = getattr(mod, "__file__", None)
        if not f:
            continue
        p = Path(f).resolve()
        for parent in p.parents:
            if parent.name == "gen" and parent not in seen:
                seen.append(parent)
                break


def _candidate_gen_dirs():
    seen = []
    _gen_dirs_above(deploy_executor.__file__, seen)
    _gen_dirs_above(os.getcwd(), seen)
    _gen_dirs_above(__file__, seen)
    _gen_dirs_from_loaded_modules(seen)
    return seen


_GEN_CACHE = []


def _find_dep_path(slug):
    if not _GEN_CACHE:
        _GEN_CACHE.extend(_candidate_gen_dirs())
    for gen_dir in _GEN_CACHE:
        path = _module_path_in(gen_dir, slug)
        if path is not None:
            return path
    raise AssertionError(
        "dependency " + repr(slug) + " not found in any of "
        + repr([str(g) for g in _GEN_CACHE])
    )


def _load_dep(slug):
    name = slug.replace("-", "_")
    existing = sys.modules.get(name)
    if existing is not None and getattr(existing, "__file__", None):
        try:
            path = _find_dep_path(slug)
        except AssertionError:
            return existing
        if Path(existing.__file__).resolve() == path.resolve():
            return existing
        return load_module(str(path), name)
    path = _find_dep_path(slug)
    return load_module(str(path), name)


@pytest.fixture(scope="module")
def deps():
    return {
        "manifest_types": _load_dep("manifest-types"),
        "migration_planner": _load_dep("migration-planner"),
        "connectors": _load_dep("connectors"),
        "project_config": _load_dep("project-config"),
        "dialect_core": _load_dep("dialect-core"),
    }


def _connect(deps):
    pc = deps["project_config"]
    target = pc.TargetConfig(
        profile_name=PROJECT,
        target_name=TARGET,
        type="duckdb",
        schema="main",
        database=None,
        threads=1,
        credentials={"path": ":memory:"},
    )
    return deps["connectors"].connect(target)


def _manifest(deps):
    mt = deps["manifest_types"]
    return mt.manifest_from_dict({
        "metadata": mt.new_metadata(),
        "project_name": PROJECT,
        "target_name": TARGET,
        "adapter_type": "duckdb",
        "defaults": {"enforcement": "auto", "strict_constraints": False},
        "nodes": {},
    })


def _step(index, phase, kind, classification, name, sql, description):
    return {
        "index": index,
        "phase": phase,
        "kind": kind,
        "classification": classification,
        "unique_id": "entity.shop." + name,
        "relation_key": "main." + name,
        "sql": sql,
        "description": description,
        "reasons": [],
    }


def _plan(deps, tmp_path, first_sql):
    mt = deps["manifest_types"]
    steps = [
        _step(1, "create_table", "create_table", "additive", "t1",
              first_sql, "create table main.t1"),
        _step(2, "validate", "validate_constraint", "safe", "v2",
              "CREATE TABLE v2 (x INTEGER)", "validate constraint ck_v2"),
        _step(3, "validate", "validate_constraint", "safe", "v3",
              "NOT VALID SQL", "validate constraint ck_v3"),
        _step(4, "validate", "validate_constraint", "safe", "v4",
              "CREATE TABLE v4 (x INTEGER)", "validate constraint ck_v4"),
    ]
    plan_dict = {
        "metadata": mt.new_metadata(),
        "project_name": PROJECT,
        "target_name": TARGET,
        "adapter_type": "duckdb",
        "steps": steps,
        "summary": {"additive": 1, "safe": 3, "destructive": 0},
        "has_destructive": False,
        "enforcement": {},
        "warnings": [],
        "unmanaged": [],
    }
    path = tmp_path / "plan.json"
    path.write_text(json.dumps(plan_dict), encoding="utf-8")
    return deps["migration_planner"].read_plan(str(path))


def _tables(connection):
    rows = connection.query("SELECT table_name FROM information_schema.tables")
    return {str(r["table_name"]).lower() for r in rows}


def _step_statuses(result):
    steps = sorted(field(result, "steps"), key=lambda s: field(s, "index"))
    return [field(s, "status") for s in steps]


def test_ac_exec_010_validate_failure_is_partial(deps, tmp_path):
    mt = deps["manifest_types"]
    dialect = deps["dialect_core"].BaseDialect()
    assert dialect.capabilities.transactional_ddl is True
    connection = _connect(deps)
    try:
        manifest = _manifest(deps)
        plan = _plan(deps, tmp_path, "CREATE TABLE t1 (x INTEGER)")
        result = deploy_executor.apply(
            plan,
            connection,
            dialect,
            manifest=manifest,
            audit_schema=AUDIT_SCHEMA,
            hooks_end=["CREATE TABLE h (x INTEGER)"],
        )
        assert field(result, "status") == "partial"
        assert _step_statuses(result) == ["success", "success", "error", "success"]

        tables = _tables(connection)
        for name in ("t1", "h", "v2", "v4"):
            assert name in tables, name

        invocation_id = field(result, "invocation_id")
        rows = connection.query(
            "SELECT status, manifest_json FROM " + AUDIT_SCHEMA
            + ".dmt_audit WHERE invocation_id = ?",
            [invocation_id],
        )
        assert len(rows) == 1
        assert rows[0]["status"] == "partial"
        expected = json.loads(json.dumps(mt.manifest_to_dict(manifest)))
        assert json.loads(rows[0]["manifest_json"]) == expected

        previous = deploy_executor.read_previous(
            connection, dialect, AUDIT_SCHEMA, PROJECT, TARGET
        )
        assert previous is not None
        assert json.loads(json.dumps(mt.manifest_to_dict(previous))) == expected
    finally:
        connection.close()


def test_ac_exec_010_non_validate_failure_skips_validate(deps, tmp_path):
    dialect = deps["dialect_core"].BaseDialect()
    connection = _connect(deps)
    try:
        manifest = _manifest(deps)
        plan = _plan(deps, tmp_path, "THIS IS NOT SQL AT ALL")
        result = deploy_executor.apply(
            plan,
            connection,
            dialect,
            manifest=manifest,
            audit_schema=AUDIT_SCHEMA,
            hooks_end=["CREATE TABLE h (x INTEGER)"],
        )
        assert field(result, "status") == "error"
        assert _step_statuses(result) == ["error", "skipped", "skipped", "skipped"]

        tables = _tables(connection)
        assert "v2" not in tables
        assert "v4" not in tables
    finally:
        connection.close()