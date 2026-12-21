# hotdocs-criterion: sha256:fa6a6e0a1617386334c4fdc767f5f7de195617f80d33bd4478f580552b6bcc2f
import json

import migration_planner


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


METADATA = {
    "dmt_schema_version": 1,
    "dmt_version": "0.1.0",
    "generated_at": "2026-11-16T10:00:00Z",
    "invocation_id": "00000000-0000-0000-0000-000000000000",
}


def make_step(index, phase, kind, classification, unique_id, relation_key, sql, description):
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


def make_plan(tmp_path, name, steps, summary):
    d = {
        "metadata": dict(METADATA),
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
    path = tmp_path / (name + ".json")
    path.write_text(json.dumps(d), encoding="utf-8")
    return migration_planner.read_plan(str(path))


def test_render_single_step_and_empty_plan(tmp_path):
    one = make_plan(
        tmp_path,
        "one",
        [
            make_step(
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
    empty = make_plan(
        tmp_path, "empty", [], {"additive": 0, "safe": 0, "destructive": 0}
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


def test_render_groups_consecutive_steps(tmp_path):
    steps = [
        make_step(
            1,
            "rebuild",
            "rebuild_table",
            "destructive",
            "entity.shop.t",
            "core.t",
            "CREATE TABLE a (id INTEGER)",
            "rebuild core.t: x",
        ),
        make_step(
            2,
            "rebuild",
            "rebuild_table",
            "destructive",
            "entity.shop.t",
            "core.t",
            "DROP TABLE t",
            "rebuild core.t: x",
        ),
        make_step(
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
    p = make_plan(
        tmp_path, "grouped", steps, {"additive": 0, "safe": 1, "destructive": 1}
    )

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