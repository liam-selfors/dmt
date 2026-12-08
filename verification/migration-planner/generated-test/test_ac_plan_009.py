# hotdocs-criterion: sha256:17cf8896391542d91cc60faf53722f1f3841a7cd3641f6a94f532629cc4de159
import json
import os

import migration_planner


def _metadata():
    return {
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


def _plan_dict(steps, summary):
    return {
        "metadata": _metadata(),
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


def _load_plan(tmp_path, name, plan_dict):
    directory = tmp_path / name
    directory.mkdir()
    path = directory / "plan.json"
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(plan_dict, fh)
    return migration_planner.read_plan(os.fspath(path))


def test_render_sql_single_step_and_empty_plan(tmp_path):
    one = _load_plan(
        tmp_path,
        "one",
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
        ),
    )
    empty = _load_plan(
        tmp_path,
        "empty",
        _plan_dict([], {"additive": 0, "safe": 0, "destructive": 0}),
    )

    first = migration_planner.render_sql(one)
    second = migration_planner.render_sql(empty)

    assert first == (
        "-- dmt plan for shop on dev (duckdb)\n"
        "-- 1 additive, 0 safe, 0 destructive\n"
        "\n"
        "-- [1] additive: create schema core\n"
        "CREATE SCHEMA IF NOT EXISTS core;\n"
    )
    assert second.endswith("-- no changes\n")


def test_render_sql_groups_run_of_steps(tmp_path):
    steps = [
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
    ]
    p = _load_plan(
        tmp_path,
        "grouped",
        _plan_dict(steps, {"additive": 0, "safe": 1, "destructive": 1}),
    )

    rendered = migration_planner.render_sql(p)

    assert rendered == (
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