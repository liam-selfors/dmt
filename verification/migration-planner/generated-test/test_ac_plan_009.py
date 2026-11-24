# hotdocs-criterion: sha256:04c6ca383fc94367d795bb44857097da954a96b794fbd0841d176f728765a7b2
import json

import migration_planner


METADATA = {
    "dmt_schema_version": 1,
    "dmt_version": "0.1.0",
    "generated_at": "2026-11-16T10:00:00Z",
    "invocation_id": "00000000-0000-0000-0000-000000000000",
}


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _plan_dict(steps, summary):
    return {
        "metadata": dict(METADATA),
        "project_name": "shop",
        "target_name": "dev",
        "adapter_type": "duckdb",
        "steps": steps,
        "summary": summary,
        "has_destructive": False,
        "enforcement": {},
        "warnings": [],
        "unmanaged": [],
    }


def _build_plan(d, tmp_path, name):
    plan_cls = getattr(migration_planner, "Plan", None)
    step_cls = getattr(migration_planner, "PlanStep", None)
    if plan_cls is not None and step_cls is not None:
        kwargs = dict(d)
        kwargs["steps"] = [step_cls(**s) for s in d["steps"]]
        return plan_cls(**kwargs)
    directory = tmp_path / name
    directory.mkdir()
    path = directory / "plan.json"
    path.write_text(json.dumps(d, indent=2), encoding="utf-8")
    return migration_planner.read_plan(str(path))


def test_render_sql_header_steps_and_empty_plan(tmp_path):
    step = {
        "index": 1,
        "phase": "create_table",
        "kind": "create_table",
        "classification": "additive",
        "unique_id": "entity.shop.customer",
        "relation_key": "core.customer",
        "sql": "CREATE SCHEMA IF NOT EXISTS core",
        "description": "create schema core",
    }
    one = _build_plan(
        _plan_dict([step], {"additive": 1, "safe": 0, "destructive": 0}),
        tmp_path,
        "one",
    )
    empty = _build_plan(
        _plan_dict([], {"additive": 0, "safe": 0, "destructive": 0}),
        tmp_path,
        "empty",
    )

    assert len(field(one, "steps")) == 1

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
    assert second.startswith("-- dmt plan for shop on dev (duckdb)\n")