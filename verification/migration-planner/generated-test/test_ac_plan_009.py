# hotdocs-criterion: sha256:fa05d78b3d55dc50be589e3a4b66d4706f9b76941610b8ebf6db92616d0e3ef3
"""AC-PLAN-009: render_sql renders a header, one block per group_steps group,
and "-- no changes" for an empty plan."""

import migration_planner


def _metadata():
    return {
        "dmt_schema_version": 1,
        "dmt_version": "0.0.0",
        "generated_at": "2026-11-16T10:00:00Z",
        "invocation_id": "test-invocation",
    }


def _step(index, phase, kind, classification, unique_id, relation_key, sql, description):
    return migration_planner.PlanStep(
        index=index,
        phase=phase,
        kind=kind,
        classification=classification,
        unique_id=unique_id,
        relation_key=relation_key,
        sql=sql,
        description=description,
        reasons=[],
        can_be_refused=False,
    )


def _plan(steps, summary):
    return migration_planner.Plan(
        metadata=_metadata(),
        project_name="shop",
        target_name="dev",
        adapter_type="duckdb",
        steps=steps,
        summary=summary,
        has_destructive=summary["destructive"] > 0,
        enforcement={},
        warnings=[],
        unmanaged=[],
    )


def test_single_additive_step_and_empty_plan():
    one = _plan(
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
    )
    empty = _plan([], {"additive": 0, "safe": 0, "destructive": 0})

    first = migration_planner.render_sql(one)
    second = migration_planner.render_sql(empty)

    assert first == (
        "-- dmt plan for shop on dev (duckdb)\n"
        "-- 1 additive, 0 safe, 0 destructive\n"
        "\n"
        "-- [1] additive: create schema core\n"
        "CREATE SCHEMA IF NOT EXISTS core;\n"
    )
    assert isinstance(second, str)
    assert second.endswith("-- no changes\n")


def test_grouped_rebuild_and_safe_step():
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
    p = _plan(steps, {"additive": 0, "safe": 1, "destructive": 1})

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