# hotdocs-criterion: sha256:e0a758e9bb687c943572efa686075dfb2c1e118e35cefc3264302f49d4f0bac9
import importlib.util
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


def _dependency(slug):
    module_name = slug.replace("-", "_")
    base = _gen_dir() / slug
    flat = base / (module_name + ".py")
    path = flat if flat.is_file() else base / module_name / "__init__.py"
    existing = sys.modules.get(module_name)
    if existing is not None and getattr(existing, "__file__", None):
        if os.path.realpath(existing.__file__) == os.path.realpath(str(path)):
            return existing
    return load_module(str(path), module_name)


class RecordingConnection:
    adapter_type = "duckdb"

    def __init__(self):
        self.calls = []

    def execute(self, sql, params=None):
        self.calls.append(("execute", sql, params))
        return None

    def query(self, sql, params=None):
        self.calls.append(("query", sql, params))
        return []

    def begin(self):
        self.calls.append(("begin", None, None))

    def commit(self):
        self.calls.append(("commit", None, None))

    def rollback(self):
        self.calls.append(("rollback", None, None))

    def close(self):
        self.calls.append(("close", None, None))

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()
        return False

    def statements(self):
        return [c for c in self.calls if c[0] in ("execute", "query")]


def _manifest():
    mt = _dependency("manifest-types")
    return mt.Manifest(
        metadata=mt.new_metadata(),
        project_name="shop",
        target_name="dev",
        adapter_type="duckdb",
        defaults={"enforcement": "auto", "strict_constraints": False},
        nodes={},
    )


def _dialect():
    dc = _dependency("dialect-core")
    return dc.BaseDialect()


def _step(mp, index, phase, kind, classification, unique_id, relation_key, sql, description):
    return mp.PlanStep(
        index=index,
        phase=phase,
        kind=kind,
        classification=classification,
        unique_id=unique_id,
        relation_key=relation_key,
        sql=sql,
        description=description,
        reasons=[],
    )


def _plan(mp, steps, summary):
    mt = _dependency("manifest-types")
    return mp.Plan(
        metadata=mt.new_metadata(),
        project_name="shop",
        target_name="dev",
        adapter_type="duckdb",
        steps=steps,
        summary=summary,
        has_destructive=True,
        enforcement={},
        warnings=[],
        unmanaged=[],
    )


def test_single_destructive_step_refused_before_any_sql():
    mp = _dependency("migration-planner")
    steps = [
        _step(mp, 1, "create_table", "create_table", "additive",
              "entity.shop.customer", "core.customer",
              "CREATE TABLE core.customer (\n  id INTEGER\n)",
              "create table core.customer"),
        _step(mp, 2, "drop", "drop_table", "destructive",
              "entity.shop.old", "core.old",
              "DROP TABLE core.old",
              "drop table core.old"),
    ]
    plan = _plan(mp, steps, {"additive": 1, "safe": 0, "destructive": 1})
    conn = RecordingConnection()

    with pytest.raises(deploy_executor.PolicyRefused) as excinfo:
        deploy_executor.apply(
            plan, conn, _dialect(), manifest=_manifest(), audit_schema="dmt_meta"
        )

    assert "[2] drop table core.old" in str(excinfo.value)
    assert conn.statements() == []


def test_consecutive_destructive_steps_listed_once_per_run():
    mp = _dependency("migration-planner")
    steps = []
    for i, sql in enumerate(
        [
            "CREATE TABLE core.t__dmt_new (\n  x INTEGER\n)",
            "INSERT INTO core.t__dmt_new (x) SELECT x FROM core.t",
            "DROP TABLE core.t",
        ],
        start=1,
    ):
        steps.append(
            _step(mp, i, "rebuild", "rebuild", "destructive",
                  "entity.shop.t", "core.t", sql, "rebuild core.t: x")
        )
    steps.append(
        _step(mp, 4, "alter_column", "drop_column", "destructive",
              "entity.shop.u", "core.u",
              "ALTER TABLE core.u DROP COLUMN c",
              "drop column core.u.c")
    )
    plan = _plan(mp, steps, {"additive": 0, "safe": 0, "destructive": 2})
    conn = RecordingConnection()

    with pytest.raises(deploy_executor.PolicyRefused) as excinfo:
        deploy_executor.apply(
            plan, conn, _dialect(), manifest=_manifest(), audit_schema="dmt_meta"
        )

    message = str(excinfo.value)
    assert "[1-3] rebuild core.t: x" in message
    assert "[4] drop column core.u.c" in message
    assert message.count("rebuild core.t: x") == 1
    assert conn.statements() == []