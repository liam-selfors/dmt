# hotdocs-criterion: sha256:9092e8969a76daa4873ec6b42eb315c53610f7203ae57978d60ac9a10ba6e063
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


def _gen_dir():
    return next(
        p for p in Path(deploy_executor.__file__).resolve().parents if p.name == "gen"
    )


def _load_dep(slug):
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


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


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


def _metadata():
    return {
        "dmt_schema_version": 1,
        "dmt_version": "0.0.0",
        "generated_at": "2026-11-16T10:00:00Z",
        "invocation_id": "00000000-0000-0000-0000-000000000000",
    }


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
        "reasons": [],
    }


def _make_plan(tmp_path, steps, summary):
    planner = _load_dep("migration-planner")
    d = {
        "metadata": _metadata(),
        "project_name": "shop",
        "target_name": "dev",
        "adapter_type": "duckdb",
        "steps": steps,
        "summary": summary,
        "has_destructive": True,
        "enforcement": {},
        "warnings": [],
        "unmanaged": [],
    }
    path = tmp_path / "plan.json"
    path.write_text(json.dumps(d), encoding="utf-8")
    return planner.read_plan(str(path))


def _make_manifest():
    mt = _load_dep("manifest-types")
    return mt.manifest_from_dict(
        {
            "metadata": _metadata(),
            "project_name": "shop",
            "target_name": "dev",
            "adapter_type": "duckdb",
            "defaults": {"enforcement": "auto", "strict_constraints": False},
            "nodes": {},
        }
    )


def _make_dialect():
    dc = _load_dep("dialect-core")
    return dc.BaseDialect()


def test_single_destructive_step_refused_before_any_sql(tmp_path):
    steps = [
        _step(1, "create_table", "create_table", "additive", "entity.shop.a",
              "core.a", "CREATE TABLE core.a (\n  id INTEGER\n)", "create table core.a"),
        _step(2, "drop", "drop_table", "destructive", "entity.shop.old",
              "core.old", "DROP TABLE core.old", "drop table core.old"),
    ]
    plan = _make_plan(tmp_path, steps, {"additive": 1, "safe": 0, "destructive": 1})
    conn = RecordingConnection()

    with pytest.raises(deploy_executor.PolicyRefused) as excinfo:
        deploy_executor.apply(
            plan, conn, _make_dialect(),
            manifest=_make_manifest(), audit_schema="dmt_meta",
        )

    assert "[2] drop table core.old" in str(excinfo.value)
    assert conn.statements == []


def test_run_of_destructive_steps_listed_once(tmp_path):
    steps = [
        _step(1, "rebuild", "rebuild", "destructive", "entity.shop.t", "core.t",
              "CREATE TABLE core.t__dmt_new (\n  x INTEGER\n)", "rebuild core.t: x"),
        _step(2, "rebuild", "rebuild", "destructive", "entity.shop.t", "core.t",
              "INSERT INTO core.t__dmt_new (x) SELECT x FROM core.t", "rebuild core.t: x"),
        _step(3, "rebuild", "rebuild", "destructive", "entity.shop.t", "core.t",
              "DROP TABLE core.t", "rebuild core.t: x"),
        _step(4, "drop", "drop_column", "destructive", "entity.shop.u", "core.u",
              "ALTER TABLE core.u DROP COLUMN c", "drop column core.u.c"),
    ]
    plan = _make_plan(tmp_path, steps, {"additive": 0, "safe": 0, "destructive": 2})
    conn = RecordingConnection()

    with pytest.raises(deploy_executor.PolicyRefused) as excinfo:
        deploy_executor.apply(
            plan, conn, _make_dialect(),
            manifest=_make_manifest(), audit_schema="dmt_meta",
        )

    msg = str(excinfo.value)
    assert "[1-3] rebuild core.t: x" in msg
    assert "[4] drop column core.u.c" in msg
    assert msg.count("rebuild core.t: x") == 1
    assert conn.statements == []