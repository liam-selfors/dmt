# hotdocs-criterion: sha256:9bad5142cea74900dfd951d714f4e6044cede4d43e4be1a8a931cf7090cad0c8
"""CS-MPD-001: one model plans offline for every adapter type.

Given a project with entities "customer" and "orders" (orders references
customer) and a profile with one target for each of the ten adapter types,
when "dmt plan --offline --target <t>" runs for each target, then every run
exits 0, every rendered statement parses with sqlglot in that target's
dialect (except synapse and fabric CREATE TABLE statements containing
NOT ENFORCED), and "customer" is created before "orders".
"""

import json
import os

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


def write_project(project_dir):
    project_dir = str(project_dir)
    with open(os.path.join(project_dir, "dmt_project.yml"), "w") as fh:
        fh.write("name: shop\n")
        fh.write("config-version: 1\n")

    duckdb_path = os.path.join(project_dir, "dev.duckdb")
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
        lines.append("    " + adapter + ":")
        lines.append("      type: " + adapter)
        if adapter == "duckdb":
            lines.append("      path: " + json.dumps(duckdb_path))
        lines.append("      schema: main")
    with open(os.path.join(project_dir, "profiles.yml"), "w") as fh:
        fh.write("\n".join(lines) + "\n")

    models_dir = os.path.join(project_dir, "models")
    os.makedirs(models_dir, exist_ok=True)
    model = "\n".join(
        [
            "version: 1",
            "entities:",
            "  - name: customer",
            "    columns:",
            "      - name: id",
            "        type: bigint",
            "        primary_key: true",
            "      - name: email",
            "        type: string(320)",
            "        nullable: false",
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
            "",
        ]
    )
    with open(os.path.join(models_dir, "shop.yml"), "w") as fh:
        fh.write(model)
    return project_dir


def is_exempt(adapter, sql):
    if adapter not in ("synapse", "fabric"):
        return False
    text = " ".join(sql.upper().split())
    return text.startswith("CREATE TABLE") and "NOT ENFORCED" in text


def created_entity(step):
    kind = field(step, "kind")
    if kind != "create_table":
        return None
    unique_id = field(step, "unique_id") or ""
    for name in ("customer", "orders"):
        if unique_id == "entity.shop." + name or unique_id.endswith("." + name):
            return name
    return None


@pytest.mark.parametrize("adapter", ADAPTERS)
def test_offline_plan_renders_parseable_ddl_for_every_adapter(adapter, tmp_path, capsys):
    project_dir = write_project(tmp_path)

    code = deploy_task.main(
        [
            "plan",
            "--offline",
            "--target",
            adapter,
            "--project-dir",
            project_dir,
            "--profiles-dir",
            project_dir,
        ]
    )
    captured = capsys.readouterr()
    assert code == 0, (
        "plan --offline --target " + adapter + " exited " + repr(code)
        + "\nstdout:\n" + captured.out + "\nstderr:\n" + captured.err
    )

    plan_path = os.path.join(project_dir, "target", "plan.json")
    assert os.path.isfile(plan_path), "plan.json not written for " + adapter
    with open(plan_path) as fh:
        plan = json.load(fh)

    steps = field(plan, "steps")
    assert steps, "plan for " + adapter + " has no steps"

    read = SQLGLOT_DIALECT[adapter]
    failures = []
    for step in steps:
        sql = field(step, "sql")
        if not sql or not sql.strip():
            continue
        if is_exempt(adapter, sql):
            continue
        try:
            parsed = sqlglot.parse(sql, read=read)
        except Exception as exc:  # sqlglot ParseError / TokenError
            failures.append(sql + "\n  -> " + str(exc))
            continue
        if not [p for p in parsed if p is not None]:
            failures.append(sql + "\n  -> parsed to nothing")
    assert not failures, (
        "statements that do not parse in sqlglot dialect " + read + " ("
        + adapter + "):\n" + "\n".join(failures)
    )

    order = []
    for position, step in enumerate(steps):
        name = created_entity(step)
        if name is not None and name not in [n for n, _ in order]:
            order.append((name, position))
    positions = dict(order)
    assert "customer" in positions, "no create_table step for customer on " + adapter
    assert "orders" in positions, "no create_table step for orders on " + adapter
    assert positions["customer"] < positions["orders"], (
        "customer is not created before orders on " + adapter
    )