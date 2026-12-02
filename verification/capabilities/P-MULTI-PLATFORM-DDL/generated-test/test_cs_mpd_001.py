# hotdocs-criterion: sha256:c1f877c375e1fae0fd3922df060f7262d1003a032c1b7b137603bd9eb9f9e150
"""CS-MPD-001: one model plans offline for all ten adapter types.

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


def write(path, text):
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(text)


def build_project(root):
    project_dir = str(root)
    write(
        os.path.join(project_dir, "dmt_project.yml"),
        "name: shop\nconfig-version: 1\n",
    )

    duckdb_path = os.path.join(os.path.abspath(project_dir), "dev.duckdb")
    lines = [
        "shop:",
        "  target: dev",
        "  outputs:",
        "    dev:",
        "      type: duckdb",
        "      path: " + repr(duckdb_path),
        "      schema: main",
    ]
    for adapter in ADAPTERS:
        lines.append("    " + adapter + ":")
        lines.append("      type: " + adapter)
        if adapter == "duckdb":
            lines.append("      path: " + repr(duckdb_path))
        lines.append("      schema: main")
    write(os.path.join(project_dir, "profiles.yml"), "\n".join(lines) + "\n")

    models_dir = os.path.join(project_dir, "models")
    os.makedirs(models_dir)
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
    write(os.path.join(models_dir, "shop.yml"), model)
    return project_dir


def is_exempt(adapter, sql):
    upper = " ".join(sql.upper().split())
    return (
        adapter in ("synapse", "fabric")
        and upper.startswith("CREATE TABLE")
        and "NOT ENFORCED" in upper
    )


def create_position(steps, entity):
    uid = "entity.shop." + entity
    for pos, step in enumerate(steps):
        if field(step, "kind") == "create_table" and field(step, "unique_id") == uid:
            return pos
    return None


@pytest.mark.parametrize("adapter", ADAPTERS)
def test_offline_plan_renders_parseable_ddl_for_every_adapter(adapter, tmp_path, capsys):
    project_dir = build_project(tmp_path)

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
    with open(plan_path, encoding="utf-8") as fh:
        plan = json.load(fh)

    assert field(plan, "adapter_type") == adapter
    steps = field(plan, "steps")
    assert steps, "plan for " + adapter + " has no steps"

    read = SQLGLOT_DIALECT[adapter]
    for step in steps:
        sql = field(step, "sql")
        assert isinstance(sql, str) and sql.strip(), (
            "empty SQL in step " + repr(step)
        )
        if is_exempt(adapter, sql):
            continue
        try:
            parsed = sqlglot.parse(sql, read=read)
        except Exception as exc:  # noqa: BLE001 - report any parse failure
            pytest.fail(
                adapter + ": statement does not parse as " + read + ": "
                + repr(sql) + "\n" + str(exc)
            )
        assert any(p is not None for p in parsed), (
            adapter + ": statement parsed to nothing: " + repr(sql)
        )

    customer_pos = create_position(steps, "customer")
    orders_pos = create_position(steps, "orders")
    assert customer_pos is not None, adapter + ": no create_table step for customer"
    assert orders_pos is not None, adapter + ": no create_table step for orders"
    assert customer_pos < orders_pos, (
        adapter + ": orders is created before customer"
    )
    assert field(steps[customer_pos], "index") < field(steps[orders_pos], "index")