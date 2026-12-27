# hotdocs-criterion: sha256:887f4b8863114fc6f98add52bd577eb4a50988dfa605c26fea1f04ddfcd236a9
"""CS-MPD-001: one model plans offline for every adapter type.

Given a project with entities "customer" and "orders" (orders references
customer) and a profile with one target for each of the ten adapter types,
when "dmt plan --offline --target <t>" runs for each target, then every run
exits 0, every rendered statement parses with sqlglot in that target's
dialect (except synapse and fabric CREATE TABLE statements containing
NOT ENFORCED; see R-TSQL-008), and "customer" is created before "orders".
"""

import json
import os
from pathlib import Path

import pytest

import deploy_task


sqlglot = pytest.importorskip("sqlglot")


ADAPTERS = [
    "snowflake",
    "bigquery",
    "redshift",
    "databricks",
    "sqlserver",
    "synapse",
    "fabric",
    "postgres",
    "oracle",
    "duckdb",
]

SQLGLOT_DIALECT = {
    "snowflake": "snowflake",
    "bigquery": "bigquery",
    "redshift": "redshift",
    "databricks": "databricks",
    "sqlserver": "tsql",
    "synapse": "tsql",
    "fabric": "tsql",
    "postgres": "postgres",
    "oracle": "oracle",
    "duckdb": "duckdb",
}


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def target_name(adapter):
    # The duckdb output is the profile's default target "dev"; every other
    # adapter's target is named after its adapter type.
    return "dev" if adapter == "duckdb" else adapter


def write_project(project_dir):
    project_dir = Path(project_dir)
    (project_dir / "dmt_project.yml").write_text(
        "name: shop\n" + "config-version: 1\n", encoding="utf-8"
    )

    duckdb_path = str((project_dir / "dev.duckdb").resolve())
    lines = [
        "shop:",
        "  target: dev",
        "  outputs:",
        "    dev:",
        "      type: duckdb",
        "      path: " + json.dumps(duckdb_path),
        "      schema: main",
    ]
    for adapter in ADAPTERS:
        if adapter == "duckdb":
            continue
        lines.append("    " + adapter + ":")
        lines.append("      type: " + adapter)
        lines.append("      schema: main")
    (project_dir / "profiles.yml").write_text("\n".join(lines) + "\n", encoding="utf-8")

    models = project_dir / "models"
    models.mkdir()
    model_lines = [
        "version: 1",
        "entities:",
        "  - name: customer",
        "    columns:",
        "      - name: id",
        "        type: bigint",
        "        primary_key: true",
        "      - name: email",
        "        type: string(320)",
        "  - name: orders",
        "    columns:",
        "      - name: id",
        "        type: bigint",
        "        primary_key: true",
        "      - name: customer_id",
        "        type: bigint",
        "        nullable: false",
        "        references: \"ref('customer')\"",
        "      - name: amount",
        "        type: \"decimal(12,2)\"",
    ]
    (models / "shop.yml").write_text("\n".join(model_lines) + "\n", encoding="utf-8")


def step_entity(step):
    uid = field(step, "unique_id")
    if uid:
        return str(uid).split(".")[-1].lower()
    rk = field(step, "relation_key")
    if rk:
        return str(rk).split(".")[-1].strip('"`[]').lower()
    return None


def is_unparseable_tsql_exception(adapter, sql):
    if adapter not in ("synapse", "fabric"):
        return False
    text = sql.strip().upper()
    return text.startswith("CREATE TABLE") and "NOT ENFORCED" in text


@pytest.mark.parametrize("adapter", ADAPTERS)
def test_offline_plan_renders_parseable_ordered_ddl(adapter, tmp_path, capsys):
    project_dir = tmp_path / "shop"
    project_dir.mkdir()
    write_project(project_dir)

    plan_json = project_dir / "target" / "plan.json"
    assert not plan_json.exists()

    argv = [
        "plan",
        "--offline",
        "--target",
        target_name(adapter),
        "--project-dir",
        str(project_dir),
        "--profiles-dir",
        str(project_dir),
    ]
    code = deploy_task.main(argv)
    out = capsys.readouterr()
    assert code == 0, (
        "dmt plan --offline --target " + target_name(adapter) + " exited "
        + repr(code) + "\nstdout:\n" + out.out + "\nstderr:\n" + out.err
    )

    assert plan_json.is_file(), "plan.json was not written for " + adapter
    plan = json.loads(plan_json.read_text(encoding="utf-8"))
    steps = field(plan, "steps")
    assert steps, "plan for " + adapter + " has no steps"

    read = SQLGLOT_DIALECT[adapter]
    failures = []
    for step in steps:
        sql = field(step, "sql")
        assert isinstance(sql, str) and sql.strip(), (
            "step without SQL in " + adapter + " plan: " + repr(step)
        )
        if is_unparseable_tsql_exception(adapter, sql):
            continue
        try:
            parsed = sqlglot.parse(sql, read=read)
        except Exception as exc:  # sqlglot ParseError / TokenError
            failures.append(repr(sql) + " -> " + type(exc).__name__ + ": " + str(exc))
            continue
        if not [p for p in parsed if p is not None]:
            failures.append(repr(sql) + " -> parsed to nothing")
    assert not failures, (
        "statements that do not parse as " + read + " for " + adapter + ":\n"
        + "\n".join(failures)
    )

    create_positions = {}
    for position, step in enumerate(steps):
        if field(step, "kind") != "create_table":
            continue
        entity = step_entity(step)
        if entity is not None and entity not in create_positions:
            create_positions[entity] = position
    assert "customer" in create_positions, (
        "no create_table step for customer in " + adapter + " plan"
    )
    assert "orders" in create_positions, (
        "no create_table step for orders in " + adapter + " plan"
    )
    assert create_positions["customer"] < create_positions["orders"], (
        "customer is not created before orders in " + adapter + " plan"
    )