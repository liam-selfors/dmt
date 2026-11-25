# hotdocs-criterion: sha256:5ecd70a2a454a1e38331ac11e0de83ca320632e036dc524542179794cd9f2567
import importlib.util
import io
import json
import os
import sys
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


def _gen_dir():
    return next(p for p in Path(deploy_executor.__file__).resolve().parents if p.name == "gen")


def _dep(slug):
    module_name = slug.replace("-", "_")
    base = _gen_dir() / slug
    flat = base / (module_name + ".py")
    path = flat if flat.is_file() else base / module_name / "__init__.py"
    existing = sys.modules.get(module_name)
    if existing is not None:
        f = getattr(existing, "__file__", None)
        if f and Path(f).resolve() == path.resolve():
            return existing
    return load_module(str(path), module_name)


def _node_dict():
    return {
        "unique_id": "entity.shop.customer",
        "resource_type": "entity",
        "package": "shop",
        "name": "customer",
        "database": None,
        "schema": "core",
        "source_name": None,
        "description": "",
        "subject_area": None,
        "tags": [],
        "owner": None,
        "meta": {},
        "columns": [
            {
                "name": "customer_id",
                "type": "integer",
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


def test_apply_logs_step_start_and_done_events_per_step(tmp_path):
    dmt_logging = _dep("dmt-logging")
    manifest_types = _dep("manifest-types")
    migration_planner = _dep("migration-planner")
    dialect_core = _dep("dialect-core")
    connectors = _dep("connectors")
    project_config = _dep("project-config")

    metadata = manifest_types.new_metadata()
    manifest = manifest_types.manifest_from_dict({
        "metadata": metadata,
        "project_name": "shop",
        "target_name": "dev",
        "adapter_type": "duckdb",
        "defaults": {"enforcement": "auto", "strict_constraints": False},
        "nodes": {"entity.shop.customer": _node_dict()},
    })

    plan_dict = {
        "metadata": metadata,
        "project_name": "shop",
        "target_name": "dev",
        "adapter_type": "duckdb",
        "steps": [
            {
                "index": 1,
                "phase": "create_schema",
                "kind": "create_schema",
                "classification": "additive",
                "unique_id": None,
                "relation_key": "core",
                "sql": "CREATE SCHEMA IF NOT EXISTS core",
                "description": "create schema core",
            },
            {
                "index": 2,
                "phase": "create_table",
                "kind": "create_table",
                "classification": "additive",
                "unique_id": "entity.shop.customer",
                "relation_key": "core.customer",
                "sql": "CREATE TABLE core.customer (\n  customer_id INTEGER NOT NULL\n)",
                "description": "create table core.customer",
            },
        ],
        "summary": {"additive": 1, "safe": 0, "destructive": 0},
        "has_destructive": False,
        "enforcement": {"entity.shop.customer": {}},
        "warnings": [],
        "unmanaged": [],
    }
    plan_path = tmp_path / "plan.json"
    plan_path.write_text(json.dumps(plan_dict))
    plan = migration_planner.read_plan(str(plan_path))

    target = project_config.TargetConfig(
        profile_name="shop",
        target_name="dev",
        type="duckdb",
        schema="main",
        database=None,
        threads=1,
        credentials={"path": ":memory:"},
    )
    connection = connectors.connect(target)
    dialect = dialect_core.BaseDialect()

    buffer = io.StringIO()
    dmt_logging.reset()
    dmt_logging.configure(fmt="json", level="info", stream=buffer)
    try:
        result = deploy_executor.apply(
            plan,
            connection,
            dialect,
            manifest=manifest,
            audit_schema="dmt_meta",
        )
    finally:
        dmt_logging.reset()
        try:
            connection.close()
        except Exception:
            pass

    assert field(result, "status") == "success"

    records = []
    for line in buffer.getvalue().splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            records.append(json.loads(line))
        except ValueError:
            continue

    starts = [r for r in records if r.get("event") == "apply.step.start"]
    dones = [r for r in records if r.get("event") == "apply.step.done"]

    start_indexes = sorted(r.get("index") for r in starts)
    done_indexes = sorted(r.get("index") for r in dones)
    assert 1 in start_indexes and 2 in start_indexes, records
    assert 1 in done_indexes and 2 in done_indexes, records

    for r in starts + dones:
        assert r.get("level") == "info"
        assert "kind" in r

    kinds_done = {r.get("index"): r.get("kind") for r in dones}
    assert kinds_done[1] == "create_schema"
    assert kinds_done[2] == "create_table"