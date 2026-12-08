# hotdocs-criterion: sha256:44bcaeb34389ebe4c8ad5559423c318adc45edcd4ba0a3b773874eeb1893c172
"""AC-EXEC-004: transactional rollback vs. non-transactional step-by-step apply.

Given a transactional connection (DuckDB) and a plan of three steps where
step 2 is invalid SQL, when apply is called with allow_destructive True,
then the result status is error, steps are rolled_back, error, skipped, and
the table created by step 1 does not exist; and with a BaseDialect subclass
whose transactional_ddl is false the steps are success, error, skipped and
step 1's table exists.
"""

import dataclasses
import importlib.util
import json
import os
import sys
import types
from pathlib import Path

import deploy_executor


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
    for p in Path(deploy_executor.__file__).resolve().parents:
        if p.name == "gen":
            dirs.append(p)
            break
    for root in (Path.cwd(), Path(__file__).resolve().parent):
        for p in [root] + list(root.parents):
            cand = p / "gen"
            if cand.is_dir() and cand not in dirs:
                dirs.append(cand)
    return dirs


def _dep_path(slug):
    module_name = slug.replace("-", "_")
    for gen in _gen_dirs():
        base = gen / slug
        flat = base / (module_name + ".py")
        if flat.is_file():
            return flat
        pkg = base / module_name / "__init__.py"
        if pkg.is_file():
            return pkg
    raise AssertionError("dependency not found: " + slug)


_CACHE = {}


def load_dep(slug):
    if slug in _CACHE:
        return _CACHE[slug]
    module_name = slug.replace("-", "_")
    path = _dep_path(slug)
    existing = sys.modules.get(module_name)
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file and Path(existing_file).resolve() == path.resolve():
            _CACHE[slug] = existing
            return existing
    module = load_module(str(path), module_name)
    _CACHE[slug] = module
    return module


def make_non_transactional_dialect():
    dialect_core = load_dep("dialect-core")

    class NonTransactionalDialect(dialect_core.BaseDialect):
        def __init__(self, **kwargs):
            super().__init__(**kwargs)
            self.capabilities = dataclasses.replace(
                self.capabilities, transactional_ddl=False
            )

    return NonTransactionalDialect()


def make_manifest():
    manifest_types = load_dep("manifest-types")
    return manifest_types.manifest_from_dict({
        "metadata": manifest_types.new_metadata(),
        "project_name": "shop",
        "target_name": "dev",
        "adapter_type": "duckdb",
        "defaults": {"enforcement": "auto", "strict_constraints": False},
        "nodes": {},
    })


def make_step(index, name, sql):
    return {
        "index": index,
        "phase": "create_table",
        "kind": "create_table",
        "classification": "additive",
        "unique_id": "entity.shop." + name,
        "relation_key": "main." + name,
        "sql": sql,
        "description": "create table main." + name,
        "reasons": [{
            "kind": "create_table", "column": None, "constraint": None,
            "constraint_kind": None, "detail": {},
            "message": "create table main." + name,
        }],
    }


def make_plan(tmp_dir):
    manifest_types = load_dep("manifest-types")
    migration_planner = load_dep("migration-planner")
    plan_dict = {
        "metadata": manifest_types.new_metadata(),
        "project_name": "shop",
        "target_name": "dev",
        "adapter_type": "duckdb",
        "steps": [
            make_step(1, "t_one", "CREATE TABLE main.t_one (id INTEGER)"),
            make_step(2, "t_two", "THIS IS NOT VALID SQL AT ALL"),
            make_step(3, "t_three", "CREATE TABLE main.t_three (id INTEGER)"),
        ],
        "summary": {"additive": 3, "safe": 0, "destructive": 0},
        "has_destructive": False,
        "enforcement": {},
        "warnings": [],
        "unmanaged": [],
    }
    path = os.path.join(str(tmp_dir), "plan.json")
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(plan_dict, fh)
    return migration_planner.read_plan(path)


def make_connection(db_path):
    connectors = load_dep("connectors")
    kwargs = dict(
        profile_name="shop",
        target_name="dev",
        type="duckdb",
        schema="main",
        database=None,
        threads=1,
        credentials={"path": str(db_path)},
    )
    try:
        project_config = load_dep("project-config")
        target = project_config.TargetConfig(**kwargs)
    except Exception:
        target = types.SimpleNamespace(**kwargs)
    return connectors.connect(target)


def table_exists(conn, name):
    rows = conn.query(
        "SELECT table_name FROM information_schema.tables WHERE lower(table_name) = ?",
        [name],
    )
    return len(rows) > 0


def step_statuses(result):
    steps = sorted(field(result, "steps"), key=lambda s: field(s, "index"))
    return [field(s, "status") for s in steps]


def test_transactional_dialect_rolls_back_everything(tmp_path):
    dialect_core = load_dep("dialect-core")
    plan = make_plan(tmp_path)
    conn = make_connection(tmp_path / "tx.duckdb")
    try:
        dialect = dialect_core.BaseDialect()
        assert dialect.capabilities.transactional_ddl is True
        result = deploy_executor.apply(
            plan, conn, dialect,
            manifest=make_manifest(),
            audit_schema="main",
            allow_destructive=True,
        )
        assert field(result, "status") == "error"
        assert step_statuses(result) == ["rolled_back", "error", "skipped"]
        assert not table_exists(conn, "t_one")
        assert not table_exists(conn, "t_three")
    finally:
        conn.close()


def test_non_transactional_dialect_keeps_earlier_steps(tmp_path):
    plan = make_plan(tmp_path)
    conn = make_connection(tmp_path / "nontx.duckdb")
    try:
        dialect = make_non_transactional_dialect()
        assert dialect.capabilities.transactional_ddl is False
        result = deploy_executor.apply(
            plan, conn, dialect,
            manifest=make_manifest(),
            audit_schema="main",
            allow_destructive=True,
        )
        assert field(result, "status") == "error"
        assert step_statuses(result) == ["success", "error", "skipped"]
        assert table_exists(conn, "t_one")
        assert not table_exists(conn, "t_three")
    finally:
        conn.close()