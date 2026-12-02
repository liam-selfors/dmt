# hotdocs-criterion: sha256:978e96f98ad1465d2112e2287930d53512c7ffe8734eb49ef6337b80988f941b
import json

import migration_planner


METADATA = {
    "dmt_schema_version": 1,
    "dmt_version": "0.1.0",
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


def _plan_dict(steps, summary, has_destructive):
    return {
        "metadata": dict(METADATA),
        "project_name": "shop",
        "target_name": "dev",
        "adapter_type": "duckdb",
        "steps": steps,
        "summary": summary,
        "has_destructive": has_destructive,
        "enforcement": {},
        "warnings": [],
        "unmanaged": [],
    }


def _load(tmp_path, name, d):
    path = tmp_path / name
    path.write_text(json.dumps(d), encoding="utf-8")
    return migration_planner.read_plan(str(path))


def test_render_sql_single_step_and_empty_plan(tmp_path):
    one = _load(
        tmp_path,
        "plan_one.json",
        _plan_dict(
            [
                _step(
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
            False,
        ),
    )
    empty = _load(
        tmp_path,
        "plan_empty.json",
        _plan_dict([], {"additive": 0, "safe": 0, "destructive": 0}, False),
    )

    assert migration_planner.render_sql(one) == (
        "-- dmt plan for shop on dev (duckdb)\n"
        "-- 1 additive, 0 safe, 0 destructive\n"
        "\n"
        "-- [1] additive: create schema core\n"
        "CREATE SCHEMA IF NOT EXISTS core;\n"
    )
    assert migration_planner.render_sql(empty).endswith("-- no changes\n")


def test_render_sql_groups_consecutive_steps_of_one_change(tmp_path):
    p = _load(
        tmp_path,
        "plan_group.json",
        _plan_dict(
            [
                _step(
                    1,
                    "rebuild",
                    "rebuild_table",
                    "destructive",
                    "entity.shop.t",
                    "core.t",
                    "CREATE TABLE a (id INTEGER)",
                    "rebuild core.t: x",
                ),
                _step(
                    2,
                    "rebuild",
                    "rebuild_table",
                    "destructive",
                    "entity.shop.t",
                    "core.t",
                    "DROP TABLE t",
                    "rebuild core.t: x",
                ),
                _step(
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
            True,
        ),
    )

    assert migration_planner.render_sql(p) == (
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