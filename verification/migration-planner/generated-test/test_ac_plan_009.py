# hotdocs-criterion: sha256:f6a38f6c00a80e125d7487531b0bc5b76cd924086d884ff87e2c0f4c366d89ca
import json
import os

import migration_planner


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


METADATA = {
    "dmt_schema_version": 1,
    "dmt_version": "0.0.0",
    "generated_at": "2026-11-16T10:00:00Z",
    "invocation_id": "test-invocation",
}


def _step_dict(index, phase, kind, classification, unique_id, relation_key, sql, description):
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


def _plan_dict(steps, summary):
    return {
        "metadata": dict(METADATA),
        "project_name": "shop",
        "target_name": "dev",
        "adapter_type": "duckdb",
        "steps": steps,
        "summary": summary,
        "has_destructive": summary.get("destructive", 0) > 0,
        "enforcement": {},
        "warnings": [],
        "unmanaged": [],
    }


def _build_plan(d, tmp_path, name):
    plan_cls = getattr(migration_planner, "Plan", None)
    step_cls = getattr(migration_planner, "PlanStep", None)
    if plan_cls is not None and step_cls is not None:
        steps = [step_cls(**s) for s in d["steps"]]
        kwargs = dict(d)
        kwargs["steps"] = steps
        kwargs["metadata"] = dict(d["metadata"])
        kwargs["summary"] = dict(d["summary"])
        return plan_cls(**kwargs)
    path = os.path.join(str(tmp_path), name + "-plan.json")
    with open(path, "w", encoding="utf-8") as f:
        json.dump(d, f)
    return migration_planner.read_plan(path)


def test_ac_plan_009_single_step_and_empty_plan(tmp_path):
    one = _plan_dict(
        [
            _step_dict(
                1,
                "create_schema",
                "create_schema",
                "additive",
                None,
                "core",
                "CREATE SCHEMA IF NOT EXISTS core",
                "create schema core",
            )
        ],
        {"additive": 1, "safe": 0, "destructive": 0},
    )
    empty = _plan_dict([], {"additive": 0, "safe": 0, "destructive": 0})

    p1 = _build_plan(one, tmp_path, "one")
    p2 = _build_plan(empty, tmp_path, "empty")

    out1 = migration_planner.render_sql(p1)
    out2 = migration_planner.render_sql(p2)

    assert out1 == (
        "-- dmt plan for shop on dev (duckdb)\n"
        "-- 1 additive, 0 safe, 0 destructive\n"
        "\n"
        "-- [1] additive: create schema core\n"
        "CREATE SCHEMA IF NOT EXISTS core;\n"
    )
    assert out2.endswith("-- no changes\n")


def test_ac_plan_009_grouped_run_and_single(tmp_path):
    d = _plan_dict(
        [
            _step_dict(
                1,
                "rebuild",
                "rebuild_table",
                "destructive",
                "entity.shop.t",
                "core.t",
                "CREATE TABLE a (id INTEGER)",
                "rebuild core.t: x",
            ),
            _step_dict(
                2,
                "rebuild",
                "rebuild_table",
                "destructive",
                "entity.shop.t",
                "core.t",
                "DROP TABLE t",
                "rebuild core.t: x",
            ),
            _step_dict(
                3,
                "drop_constraint",
                "drop_constraint",
                "safe",
                "entity.shop.u",
                "core.u",
                "ALTER TABLE core.u DROP CONSTRAINT c",
                "drop check c on core.u: (a > 0)",
            ),
        ],
        {"additive": 0, "safe": 1, "destructive": 1},
    )
    p = _build_plan(d, tmp_path, "grouped")
    out = migration_planner.render_sql(p)

    assert out == (
        "-- dmt plan for shop on dev (duckdb)\n"
        "-- 0 additive, 1 safe, 1 destructive\n"
        "\n"
        "-- [1-2] destructive: rebuild core.t: x\n"
        "CREATE TABLE a (id INTEGER);\n"
        "DROP TABLE t;\n"
        "\n"
        "-- [3] safe: drop check c on core.u: (a > 0)\n"
        "ALTER TABLE core.u DROP CONSTRAINT c;\n"
    )