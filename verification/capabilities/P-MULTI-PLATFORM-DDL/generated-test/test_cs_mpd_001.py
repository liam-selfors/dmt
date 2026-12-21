# hotdocs-criterion: sha256:3e143edb8b5a906a81f40912bd8a322e8a1e6dee8d0c17c788df4a582732910e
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
import re

import pytest

import deploy_task

sqlglot = pytest.importorskip("sqlglot")
from sqlglot.errors import ErrorLevel  # noqa: E402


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
        fh.write("name: shop\n" + "config-version: 1\n")

    duckdb_path = os.path.join(project_dir, "dev.duckdb")
    profile = "shop:\n" + "  target: dev\n" + "  outputs:\n"
    profile += "    dev:\n"
    profile += "      type: duckdb\n"
    profile += "      path: " + json.dumps(duckdb_path) + "\n"
    profile += "      schema: main\n"
    for adapter in ADAPTERS:
        if adapter == "duckdb":
            continue
        profile += "    " + adapter + ":\n"
        profile += "      type: " + adapter + "\n"
        profile += "      schema: main\n"
    with open(os.path.join(project_dir, "profiles.yml"), "w") as fh:
        fh.write(profile)

    models_dir = os.path.join(project_dir, "models")
    os.makedirs(models_dir, exist_ok=True)
    model = (
        "version: 1\n"
        "entities:\n"
        "  - name: customer\n"
        "    description: Customers\n"
        "    columns:\n"
        "      - name: id\n"
        "        type: bigint\n"
        "        primary_key: true\n"
        "      - name: email\n"
        "        type: string(320)\n"
        "        nullable: false\n"
        "  - name: orders\n"
        "    description: Orders\n"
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
    )
    with open(os.path.join(models_dir, "shop.yml"), "w") as fh:
        fh.write(model)
    return project_dir


def is_create_table(sql):
    return re.match(r"^\s*CREATE\s+(\w+\s+)*TABLE\b", sql, re.IGNORECASE) is not None


def is_exempt(adapter, sql):
    return (
        adapter in ("synapse", "fabric")
        and is_create_table(sql)
        and "NOT ENFORCED" in sql.upper()
    )


def first_create_index(steps, entity):
    for step in steps:
        kind = field(step, "kind")
        unique_id = field(step, "unique_id") or ""
        relation_key = step.get("relation_key") if isinstance(step, dict) else getattr(step, "relation_key", None)
        if kind != "create_table":
            continue
        if unique_id.split(".")[-1] == entity or (relation_key or "").split(".")[-1] == entity:
            return field(step, "index")
    return None


@pytest.mark.parametrize("adapter", ADAPTERS)
def test_offline_plan_renders_parseable_ordered_ddl(tmp_path, capsys, adapter):
    project_dir = write_project(tmp_path)
    plan_path = os.path.join(project_dir, "target", "plan.json")
    if os.path.exists(plan_path):
        os.remove(plan_path)

    target = "dev" if adapter == "duckdb" else adapter
    code = deploy_task.main(
        [
            "plan",
            "--offline",
            "--target",
            target,
            "--project-dir",
            project_dir,
            "--profiles-dir",
            project_dir,
        ]
    )
    captured = capsys.readouterr()
    assert code == 0, (
        "dmt plan --offline --target " + target + " exited " + repr(code)
        + "\nstdout:\n" + captured.out + "\nstderr:\n" + captured.err
    )

    assert os.path.isfile(plan_path), "plan did not write target/plan.json"
    with open(plan_path) as fh:
        plan = json.load(fh)

    assert field(plan, "adapter_type") == adapter
    steps = field(plan, "steps")
    assert steps, "offline plan for " + adapter + " has no steps"

    dialect = SQLGLOT_DIALECT[adapter]
    for step in steps:
        sql = field(step, "sql")
        assert isinstance(sql, str) and sql.strip(), "empty statement in plan"
        if is_exempt(adapter, sql):
            continue
        try:
            parsed = sqlglot.parse(sql, read=dialect, error_level=ErrorLevel.RAISE)
        except Exception as exc:  # pragma: no cover - failure path
            pytest.fail(
                adapter + ": statement does not parse as " + dialect + ": "
                + repr(sql) + "\n" + str(exc)
            )
        assert [e for e in parsed if e is not None], (
            adapter + ": sqlglot parsed nothing from " + repr(sql)
        )

    customer_index = first_create_index(steps, "customer")
    orders_index = first_create_index(steps, "orders")
    assert customer_index is not None, adapter + ": no create_table step for customer"
    assert orders_index is not None, adapter + ": no create_table step for orders"
    assert customer_index < orders_index, (
        adapter + ": orders (step " + repr(orders_index)
        + ") is created before customer (step " + repr(customer_index) + ")"
    )