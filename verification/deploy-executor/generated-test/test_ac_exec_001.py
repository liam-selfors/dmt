# hotdocs-criterion: sha256:c887a920805f11803a4610b21c2181f49b69f690f86bcdc319a27c0eec493c66
import importlib.util
import json
import os
import sys
from pathlib import Path

import pytest

import deploy_executor


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _gen_dir():
    return next(
        p for p in Path(deploy_executor.__file__).resolve().parents if p.name == "gen"
    )


def _dep(slug):
    module_name = slug.replace("-", "_")
    base = _gen_dir() / slug
    flat = base / (module_name + ".py")
    path = flat if flat.is_file() else base / module_name / "__init__.py"
    existing = sys.modules.get(module_name)
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file and os.path.realpath(existing_file) == os.path.realpath(str(path)):
            return existing
    return load_module(str(path), module_name)


class RecordingConnection:
    adapter_type = "duckdb"

    def __init__(self):
        self.statements = []
        self.calls = []

    def execute(self, sql, params=None):
        self.statements.append(sql)
        return None

    def query(self, sql, params=None):
        self.statements.append(sql)
        return []

    def begin(self):
        self.calls.append("begin")

    def commit(self):
        self.calls.append("commit")

    def rollback(self):
        self.calls.append("rollback")

    def close(self):
        self.calls.append("close")

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()
        return False


def _step(index, phase, kind, classification, unique_id, relation_key, sql, description):
    return {
        "index": index,
        "phase": phase,
        "kind": kind,
        "classification": classification,
        "unique_id": unique_id,
        "relation_key": relation_key,
        "sql": sql,
        "description": description,
        "reasons": [
            {
                "kind": kind,
                "column": None,
                "constraint": None,
                "constraint_kind": None,
                "detail": {},
                "message": description,
            }
        ],
    }


def _make_plan(tmp_path, steps):
    manifest_types = _dep("manifest-types")
    migration_planner = _dep("migration-planner")
    summary = {"additive": 0, "safe": 0, "destructive": 0}
    for s in steps:
        summary[s["classification"]] += 1
    plan_dict = {
        "metadata": manifest_types.new_metadata(),
        "project_name": "shop",
        "target_name": "dev",
        "adapter_type": "duckdb",
        "steps": steps,
        "summary": summary,
        "has_destructive": summary["destructive"] > 0,
        "enforcement": {},
        "warnings": [],
        "unmanaged": [],
    }
    path = tmp_path / "plan.json"
    path.write_text(json.dumps(plan_dict), encoding="utf-8")
    return migration_planner.read_plan(str(path))


def _make_manifest():
    manifest_types = _dep("manifest-types")
    return manifest_types.manifest_from_dict(
        {
            "metadata": manifest_types.new_metadata(),
            "project_name": "shop",
            "target_name": "dev",
            "adapter_type": "duckdb",
            "defaults": {"enforcement": "auto", "strict_constraints": False},
            "nodes": {},
        }
    )


def _make_dialect():
    dialect_core = _dep("dialect-core")
    return dialect_core.BaseDialect()


def test_single_destructive_step_refused_before_any_sql(tmp_path):
    steps = [
        _step(1, "create_table", "create_table", "additive", "entity.shop.new",
              "core.new", "CREATE TABLE core.new (\n  id INTEGER\n)",
              "create table core.new"),
        _step(2, "drop", "drop_table", "destructive", "entity.shop.old",
              "core.old", "DROP TABLE core.old", "drop table core.old"),
    ]
    plan = _make_plan(tmp_path, steps)
    assert field(plan, "has_destructive") is True
    conn = RecordingConnection()

    with pytest.raises(deploy_executor.PolicyRefused) as excinfo:
        deploy_executor.apply(
            plan,
            conn,
            _make_dialect(),
            manifest=_make_manifest(),
            audit_schema="dmt_meta",
        )

    assert "[2] drop table core.old" in str(excinfo.value)
    assert conn.statements == []


def test_consecutive_destructive_steps_listed_once_per_run(tmp_path):
    steps = [
        _step(1, "rebuild", "rebuild", "destructive", "entity.shop.t", "core.t",
              "CREATE TABLE core.t__dmt_new (\n  x INTEGER\n)", "rebuild core.t: x"),
        _step(2, "rebuild", "rebuild", "destructive", "entity.shop.t", "core.t",
              "INSERT INTO core.t__dmt_new (x) SELECT x FROM core.t", "rebuild core.t: x"),
        _step(3, "rebuild", "rebuild", "destructive", "entity.shop.t", "core.t",
              "DROP TABLE core.t", "rebuild core.t: x"),
        _step(4, "alter_column", "drop_column", "destructive", "entity.shop.u", "core.u",
              "ALTER TABLE core.u DROP COLUMN c", "drop column core.u.c"),
    ]
    plan = _make_plan(tmp_path, steps)
    conn = RecordingConnection()

    with pytest.raises(deploy_executor.PolicyRefused) as excinfo:
        deploy_executor.apply(
            plan,
            conn,
            _make_dialect(),
            manifest=_make_manifest(),
            audit_schema="dmt_meta",
        )

    message = str(excinfo.value)
    assert "[1-3] rebuild core.t: x" in message
    assert "[4] drop column core.u.c" in message
    assert message.count("rebuild core.t: x") == 1
    assert conn.statements == []