# hotdocs-criterion: sha256:5191ea8c06df2cb4ccfb4de756bd877caa545ffe6e97d79ed818fddf69b529c9
import json
import os

import pytest
import sqlglot

import conformance_task
import deploy_task
import dialect_bigquery
import dialect_core
import dialect_databricks
import dialect_duckdb
import dialect_oracle
import dialect_postgres
import dialect_redshift
import dialect_registry
import dialect_snowflake
import dialect_tsql
import migration_planner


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
        fh.write("name: shop\nconfig-version: 1\n")

    lines = ["shop:", "  target: dev", "  outputs:"]
    lines.append("    dev:")
    lines.append("      type: duckdb")
    lines.append("      path: " + os.path.join(project_dir, "dev.duckdb"))
    lines.append("      schema: main")
    for adapter in ADAPTERS:
        lines.append("    " + adapter + ":")
        lines.append("      type: " + adapter)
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
            "        type: string(100)",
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


@pytest.mark.parametrize("adapter", ADAPTERS)
def test_cs_mpd_001_offline_plan_for_every_adapter(tmp_path, capsys, adapter):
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
    out = capsys.readouterr()
    assert code == 0, (
        "plan --offline --target " + adapter + " exited " + repr(code)
        + "\nstdout:\n" + out.out + "\nstderr:\n" + out.err
    )

    plan_path = os.path.join(project_dir, "target", "plan.json")
    assert os.path.isfile(plan_path), "plan.json not written for " + adapter
    with open(plan_path) as fh:
        plan = json.load(fh)

    assert field(plan, "adapter_type") == adapter
    steps = field(plan, "steps")
    assert steps, "plan for " + adapter + " has no steps"

    read = SQLGLOT_DIALECT[adapter]
    for step in steps:
        sql = field(step, "sql")
        if not sql or not sql.strip():
            continue
        if (
            adapter in ("synapse", "fabric")
            and sql.lstrip().upper().startswith("CREATE TABLE")
            and "NOT ENFORCED" in sql.upper()
        ):
            continue
        try:
            parsed = sqlglot.parse(sql, read=read)
        except Exception as exc:  # sqlglot ParseError / TokenError
            pytest.fail(
                "statement does not parse in sqlglot dialect " + repr(read)
                + " for target " + adapter + ": " + repr(sql) + "\n" + str(exc)
            )
        assert any(e is not None for e in parsed), (
            "statement parsed to nothing for " + adapter + ": " + repr(sql)
        )

    create_positions = {}
    for pos, step in enumerate(steps):
        if field(step, "kind") == "create_table":
            uid = field(step, "unique_id")
            if uid not in create_positions:
                create_positions[uid] = pos
    assert "entity.shop.customer" in create_positions, (
        "no create_table step for customer on " + adapter
    )
    assert "entity.shop.orders" in create_positions, (
        "no create_table step for orders on " + adapter
    )
    assert create_positions["entity.shop.customer"] < create_positions["entity.shop.orders"], (
        "customer is not created before orders on " + adapter
    )