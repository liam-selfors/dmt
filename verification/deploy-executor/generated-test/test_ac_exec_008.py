# hotdocs-criterion: sha256:7615c4c98935ded21e700e4e25247b2e374c32c13526916f748cb80e52a8b714
import importlib.util
import io
import json
import os
import sys
import types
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


def _candidate_gen_dirs():
    seen = []
    starts = []
    try:
        starts.append(Path(deploy_executor.__file__).resolve())
    except Exception:
        pass
    starts.append(Path(os.getcwd()).resolve())
    for entry in sys.path:
        try:
            starts.append(Path(entry or ".").resolve())
        except Exception:
            pass
    for start in starts:
        chain = [start] + list(start.parents)
        for p in chain:
            if p.name == "gen" and p.is_dir():
                if p not in seen:
                    seen.append(p)
            g = p / "gen"
            if g.is_dir() and g not in seen:
                seen.append(g)
    return seen


def _module_path_in(gen_dir, slug):
    name = slug.replace("-", "_")
    base = gen_dir / slug
    flat = base / (name + ".py")
    if flat.is_file():
        return flat
    pkg = base / name / "__init__.py"
    if pkg.is_file():
        return pkg
    return None


def tool_module(slug):
    name = slug.replace("-", "_")
    for gen_dir in _candidate_gen_dirs():
        path = _module_path_in(gen_dir, slug)
        if path is None:
            continue
        existing = sys.modules.get(name)
        if existing is not None:
            existing_file = getattr(existing, "__file__", None)
            if existing_file and Path(existing_file).resolve() == path.resolve():
                return existing
        return load_module(str(path), name)
    existing = sys.modules.get(name)
    if existing is not None:
        return existing
    pytest.fail("cannot locate dependency module " + repr(slug))


def make_target():
    values = dict(
        profile_name="shop",
        target_name="dev",
        type="duckdb",
        schema="main",
        database=None,
        threads=1,
        credentials={"path": ":memory:"},
    )
    try:
        project_config = tool_module("project-config")
        return project_config.TargetConfig(**values)
    except BaseException:
        return types.SimpleNamespace(**values)


def new_connection():
    connectors = tool_module("connectors")
    return connectors.connect(make_target())


def customer_node():
    return {
        "unique_id": "entity.shop.customer",
        "resource_type": "entity",
        "package": "shop",
        "name": "customer",
        "database": None,
        "schema": "core",
        "source_name": None,
        "description": "Customers",
        "subject_area": None,
        "tags": [],
        "owner": None,
        "meta": {},
        "columns": [
            {
                "name": "customer_id",
                "type": "bigint",
                "nullable": False,
                "default": None,
                "identity": False,
                "description": "",
                "classification": None,
                "tags": [],
                "accepted_values": None,
                "meta": {},
                "renamed_from": None,
            }
        ],
        "primary_key": None,
        "unique_keys": [],
        "foreign_keys": [],
        "checks": [],
        "indexes": [],
        "physical": {},
        "grants": [],
        "renamed_from": None,
        "original_file_path": "models/customer.yml",
    }


def make_manifest():
    manifest_types = tool_module("manifest-types")
    d = {
        "metadata": manifest_types.new_metadata(),
        "project_name": "shop",
        "target_name": "dev",
        "adapter_type": "duckdb",
        "defaults": {"enforcement": "auto", "strict_constraints": False},
        "nodes": {"entity.shop.customer": customer_node()},
    }
    return manifest_types.manifest_from_dict(d)


def schema_step(index):
    return {
        "index": index,
        "phase": "create_schema",
        "kind": "create_schema",
        "classification": "additive",
        "unique_id": None,
        "relation_key": "core",
        "sql": "CREATE SCHEMA IF NOT EXISTS core",
        "description": "create schema core",
        "reasons": [],
    }


def table_step(index, sql):
    return {
        "index": index,
        "phase": "create_table",
        "kind": "create_table",
        "classification": "additive",
        "unique_id": "entity.shop.customer",
        "relation_key": "core.customer",
        "sql": sql,
        "description": "create table core.customer",
        "reasons": [
            {
                "kind": "create_table",
                "column": None,
                "constraint": None,
                "constraint_kind": None,
                "detail": {},
                "message": "create table core.customer",
            }
        ],
    }


CREATE_TABLE_SQL = "CREATE TABLE core.customer (\n  customer_id BIGINT NOT NULL\n)"
COMMENT_SQL = "COMMENT ON TABLE core.customer IS 'Customers'"


def make_plan(tmp_path, steps, additive, name="plan.json"):
    migration_planner = tool_module("migration-planner")
    manifest_types = tool_module("manifest-types")
    d = {
        "metadata": manifest_types.new_metadata(),
        "project_name": "shop",
        "target_name": "dev",
        "adapter_type": "duckdb",
        "steps": steps,
        "summary": {"additive": additive, "safe": 0, "destructive": 0},
        "has_destructive": False,
        "enforcement": {"entity.shop.customer": {}},
        "warnings": [],
        "unmanaged": [],
    }
    path = tmp_path / name
    path.write_text(json.dumps(d))
    return migration_planner.read_plan(str(path))


def make_dialect():
    dialect_core = tool_module("dialect-core")
    return dialect_core.BaseDialect(quoting=False)


def run_apply(plan):
    conn = new_connection()
    try:
        result = deploy_executor.apply(
            plan,
            conn,
            make_dialect(),
            manifest=make_manifest(),
            audit_schema="dmt_meta",
        )
    finally:
        try:
            conn.close()
        except Exception:
            pass
    assert field(result, "status") == "success"
    return result


def step_events(buf):
    out = []
    for line in buf.getvalue().splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            rec = json.loads(line)
        except ValueError:
            continue
        if not isinstance(rec, dict):
            continue
        if str(rec.get("event", "")).startswith("apply.step."):
            out.append(rec)
    return out


@pytest.fixture
def dmt_logging():
    pytest.importorskip("duckdb")
    mod = tool_module("dmt-logging")
    mod.reset()
    yield mod
    mod.reset()


def test_two_changes_logged_start_and_done(tmp_path, dmt_logging):
    steps = [schema_step(1), table_step(2, CREATE_TABLE_SQL)]

    buf = io.StringIO()
    dmt_logging.configure(fmt="json", level="debug", stream=buf)
    plan = make_plan(tmp_path, steps, 2, "plan1.json")
    run_apply(plan)

    events = [
        e for e in step_events(buf)
        if e["event"] in ("apply.step.start", "apply.step.done")
    ]
    assert [(e["event"], e["index"]) for e in events] == [
        ("apply.step.start", 1),
        ("apply.step.done", 1),
        ("apply.step.start", 2),
        ("apply.step.done", 2),
    ]
    kinds = {1: "create_schema", 2: "create_table"}
    descriptions = {1: "create schema core", 2: "create table core.customer"}
    for e in events:
        assert e["kind"] == kinds[e["index"]]
        if e["event"] == "apply.step.start":
            assert e["level"] == "debug"
        else:
            assert e["level"] == "info"
            assert e["msg"] == descriptions[e["index"]]
            assert e["label"] == "[" + str(e["index"]) + "]"

    # Second apply at level info on a fresh target.
    dmt_logging.reset()
    buf2 = io.StringIO()
    dmt_logging.configure(fmt="json", level="info", stream=buf2)
    plan2 = make_plan(tmp_path, steps, 2, "plan2.json")
    run_apply(plan2)

    events2 = step_events(buf2)
    assert len(events2) == 2
    assert [e["event"] for e in events2] == ["apply.step.done", "apply.step.done"]
    assert [e["label"] for e in events2] == ["[1]", "[2]"]


def test_multi_statement_change_reported_once(tmp_path, dmt_logging):
    steps = [
        schema_step(1),
        table_step(2, CREATE_TABLE_SQL),
        table_step(3, COMMENT_SQL),
    ]

    buf = io.StringIO()
    dmt_logging.configure(fmt="json", level="debug", stream=buf)
    plan = make_plan(tmp_path, steps, 2)
    run_apply(plan)

    events = step_events(buf)
    starts = [(i, e) for i, e in enumerate(events) if e["event"] == "apply.step.start"]
    dones = [(i, e) for i, e in enumerate(events) if e["event"] == "apply.step.done"]

    assert [e["index"] for _, e in starts] == [1, 2, 3]
    for _, e in starts:
        assert e["level"] == "debug"
    assert [e["kind"] for _, e in starts] == ["create_schema", "create_table", "create_table"]

    assert len(dones) == 2
    (pos1, d1), (pos2, d2) = dones

    assert d1["level"] == "info"
    assert d1["index"] == 1
    assert d1["last"] == 1
    assert d1["label"] == "[1]"
    assert d1["kind"] == "create_schema"
    assert d1["msg"] == "create schema core"

    assert d2["level"] == "info"
    assert d2["index"] == 2
    assert d2["last"] == 3
    assert d2["label"] == "[2-3]"
    assert d2["kind"] == "create_table"
    assert d2["msg"] == "create table core.customer"

    assert pos1 < pos2
    start3_pos = next(i for i, e in starts if e["index"] == 3)
    assert pos2 > start3_pos