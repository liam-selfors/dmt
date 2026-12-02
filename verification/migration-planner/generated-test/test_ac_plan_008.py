# hotdocs-criterion: sha256:6cae60d1285276e79049038daa2950ea20ab0f336ebad15fdc9b6dc34c9e0262
import copy
import json
from pathlib import Path

import pytest

import migration_planner


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _seed_plan_dict():
    return {
        "metadata": {
            "dmt_schema_version": 1,
            "dmt_version": "0.1.0",
            "generated_at": "2026-11-16T10:00:00Z",
            "invocation_id": "00000000-0000-0000-0000-000000000001",
        },
        "project_name": "shop",
        "target_name": "dev",
        "adapter_type": "duckdb",
        "steps": [
            {
                "index": 1,
                "phase": "create_schema",
                "kind": "create_schema",
                "classification": "additive",
                "unique_id": "entity.shop.customer",
                "relation_key": "core.customer",
                "sql": "CREATE SCHEMA IF NOT EXISTS core",
                "description": "create schema core",
                "reasons": [],
            },
            {
                "index": 2,
                "phase": "create_table",
                "kind": "create_table",
                "classification": "additive",
                "unique_id": "entity.shop.customer",
                "relation_key": "core.customer",
                "sql": "CREATE TABLE core.customer (\n"
                "  customer_id BIGINT NOT NULL,\n"
                "  CONSTRAINT pk_customer PRIMARY KEY (customer_id)\n"
                ")",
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
            },
        ],
        "summary": {"additive": 1, "safe": 0, "destructive": 0},
        "has_destructive": False,
        "enforcement": {"entity.shop.customer": {"pk_customer": "native"}},
        "warnings": [],
        "unmanaged": [],
    }


def _build_original_plan(tmp_path):
    seed_dir = tmp_path / "seed"
    seed_dir.mkdir()
    seed_path = seed_dir / "plan.json"
    seed_path.write_text(json.dumps(_seed_plan_dict(), indent=2) + "\n", encoding="utf-8")
    return migration_planner.read_plan(str(seed_path))


def test_ac_plan_008_write_and_read_plan_round_trip_and_errors(tmp_path):
    original = _build_original_plan(tmp_path)

    target = tmp_path / "target"
    assert not target.exists()
    migration_planner.write_plan(original, str(target))

    plan_json = target / "plan.json"
    plan_sql = target / "plan.sql"
    assert plan_json.is_file()

    # First: reading the written plan equals the original plan.
    reread = migration_planner.read_plan(str(plan_json))
    assert reread == original
    assert migration_planner.plan_to_dict(reread) == migration_planner.plan_to_dict(original)
    assert field(field(reread, "metadata"), "dmt_schema_version") == 1
    assert len(field(reread, "steps")) == 2

    # plan.sql exists.
    assert plan_sql.is_file()

    # Second: a missing path raises PlanError.
    missing = tmp_path / "nowhere" / "plan.json"
    assert not missing.exists()
    with pytest.raises(migration_planner.PlanError):
        migration_planner.read_plan(str(missing))

    # Third: a plan.json whose dmt_schema_version is 9 raises PlanError.
    data = json.loads(plan_json.read_text(encoding="utf-8"))
    bad = copy.deepcopy(data)
    bad["metadata"]["dmt_schema_version"] = 9
    bad_dir = tmp_path / "bad"
    bad_dir.mkdir()
    bad_path = bad_dir / "plan.json"
    bad_path.write_text(json.dumps(bad, indent=2) + "\n", encoding="utf-8")
    with pytest.raises(migration_planner.PlanError):
        migration_planner.read_plan(str(bad_path))