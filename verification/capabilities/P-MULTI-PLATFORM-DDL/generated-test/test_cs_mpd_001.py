# hotdocs-criterion: sha256:33fa5410314f1ebfbf1951ce11ddbcf68fd45971b10aab971492146ef97035be
"""CS-MPD-001: one model plans offline for all ten adapter types.

Given a project with entities "customer" and "orders" (orders references
customer) and a profile with one target for each of the ten adapter types,
when "dmt plan --offline --target <t>" runs for each target, then every run
exits 0, every rendered statement parses with sqlglot in that target's
dialect (except synapse and fabric CREATE TABLE statements containing
NOT ENFORCED; see R-TSQL-008), and "customer" is created before "orders".
"""

import json
import os

import pytest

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

sqlglot = pytest.importorskip("sqlglot")


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


# target name -> (adapter type, sqlglot dialect)
TARGETS = {
    "dev": ("duckdb", "duckdb"),
    "snowflake": ("snowflake", "snowflake"),
    "bigquery": ("bigquery", "bigquery"),
    "redshift": ("redshift", "redshift"),
    "databricks": ("databricks", "databricks"),
    "sqlserver": ("sqlserver", "tsql"),
    "synapse": ("synapse", "tsql"),
    "fabric": ("fabric", "tsql"),
    "postgres": ("postgres", "postgres"),
    "oracle": ("oracle", "oracle"),
}

MODEL = (
    "version: 1\n"
    "entities:\n"
    "  - name: customer\n"
    "    columns:\n"
    "      - name: id\n"
    "        type: bigint\n"
    "        primary_key: true\n"
    "      - name: email\n"
    "        type: string(320)\n"
    "        nullable: false\n"
    "      - name: full_name\n"
    "        type: string(200)\n"
    "  - name: orders\n"
    "    columns:\n"
    "      - name: id\n"
    "        type: bigint\n"
    "        primary_key: true\n"
    "      - name: customer_id\n"
    "        type: bigint\n"
    "        nullable: false\n"
    "        references: \"ref('customer')\"\n"
    "      - name: amount\n"
    "        type: \"decimal(12,2)\"\n"
    "      - name: order_date\n"
    "        type: date\n"
)


def write_project(project_dir):
    with open(os.path.join(project_dir, "dmt_project.yml"), "w") as f:
        f.write("name: shop\nconfig-version: 1\n")
    lines = ["shop:\n", "  target: dev\n", "  outputs:\n"]
    for target_name, (adapter, _) in TARGETS.items():
        lines.append("    " + target_name + ":\n")
        lines.append("      type: " + adapter + "\n")
        if adapter == "duckdb":
            db_path = os.path.join(project_dir, "dev.duckdb")
            lines.append("      path: " + json.dumps(db_path) + "\n")
        lines.append("      schema: main\n")
    with open(os.path.join(project_dir, "profiles.yml"), "w") as f:
        f.write("".join(lines))
    os.makedirs(os.path.join(project_dir, "models"), exist_ok=True)
    with open(os.path.join(project_dir, "models", "shop.yml"), "w") as f:
        f.write(MODEL)


def test_cs_mpd_001_plan_offline_every_adapter(tmp_path, capsys):
    project_dir = str(tmp_path / "project")
    os.makedirs(project_dir)
    write_project(project_dir)

    plan_path = os.path.join(project_dir, "target", "plan.json")
    failures = []

    for target_name, (adapter, sqlglot_dialect) in TARGETS.items():
        if os.path.exists(plan_path):
            os.remove(plan_path)

        code = deploy_task.main(
            [
                "plan",
                "--offline",
                "--target",
                target_name,
                "--project-dir",
                project_dir,
                "--profiles-dir",
                project_dir,
            ]
        )
        captured = capsys.readouterr()
        assert code == 0, (
            "plan --offline for " + adapter + " exited " + repr(code)
            + "\nstdout:\n" + captured.out + "\nstderr:\n" + captured.err
        )
        assert os.path.isfile(plan_path), "no plan.json written for " + adapter

        with open(plan_path) as f:
            plan = json.load(f)
        assert field(plan, "adapter_type") == adapter
        steps = field(plan, "steps")
        assert steps, "plan for " + adapter + " has no steps"

        customer_idx = None
        orders_idx = None
        for step in steps:
            sql = field(step, "sql")
            kind = field(step, "kind")
            uid = field(step, "unique_id")
            index = field(step, "index")
            if kind == "create_table" and uid == "entity.shop.customer" and customer_idx is None:
                customer_idx = index
            if kind == "create_table" and uid == "entity.shop.orders" and orders_idx is None:
                orders_idx = index

            if not sql or not sql.strip():
                continue
            if (
                adapter in ("synapse", "fabric")
                and sql.lstrip().upper().startswith("CREATE TABLE")
                and "NOT ENFORCED" in sql.upper()
            ):
                continue
            try:
                parsed = sqlglot.parse(sql, read=sqlglot_dialect)
                if not [p for p in parsed if p is not None]:
                    failures.append(adapter + ": nothing parsed from: " + sql)
            except Exception as exc:
                failures.append(
                    adapter + ": sqlglot (" + sqlglot_dialect + ") failed on:\n"
                    + sql + "\n" + str(exc)
                )

        assert customer_idx is not None, "no create_table step for customer on " + adapter
        assert orders_idx is not None, "no create_table step for orders on " + adapter
        assert customer_idx < orders_idx, (
            "customer must be created before orders on " + adapter
            + " (customer step " + repr(customer_idx)
            + ", orders step " + repr(orders_idx) + ")"
        )

    assert not failures, "\n\n".join(failures)