# hotdocs-criterion: sha256:af53872e8aaa6369c524c3fad76e81a6c1259d0bda99c6072ffd1924461ef39f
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


def target_name(adapter):
    return "dev" if adapter == "duckdb" else adapter


def write_project(project_dir):
    with open(os.path.join(project_dir, "dmt_project.yml"), "w") as fh:
        fh.write("name: shop\nconfig-version: 1\n")

    duckdb_path = os.path.join(os.path.abspath(project_dir), "dev.duckdb")
    lines = [
        "shop:",
        "  target: dev",
        "  outputs:",
        "    dev: {type: duckdb, path: " + json.dumps(duckdb_path) + ", schema: main}",
    ]
    for adapter in ADAPTERS:
        if adapter == "duckdb":
            continue
        lines.append("    " + adapter + ": {type: " + adapter + ", schema: main}")
    with open(os.path.join(project_dir, "profiles.yml"), "w") as fh:
        fh.write("\n".join(lines) + "\n")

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
    with open(os.path.join(models_dir, "shop.yml"), "w") as fh:
        fh.write(model)


def step_entity(step):
    uid = field(step, "unique_id") or ""
    rel = field(step, "relation_key") or ""
    for name in ("customer", "orders"):
        if uid.endswith("." + name) or rel == name or rel.endswith("." + name):
            return name
    return None


@pytest.mark.parametrize("adapter", ADAPTERS)
def test_cs_mpd_001_offline_plan_every_adapter(adapter, tmp_path):
    project_dir = str(tmp_path)
    write_project(project_dir)

    plan_path = os.path.join(project_dir, "target", "plan.json")
    if os.path.exists(plan_path):
        os.remove(plan_path)

    code = deploy_task.main(
        [
            "plan",
            "--offline",
            "--target",
            target_name(adapter),
            "--project-dir",
            project_dir,
            "--profiles-dir",
            project_dir,
        ]
    )
    assert code == 0, "dmt plan --offline --target " + target_name(adapter) + " exited " + repr(code)

    assert os.path.isfile(plan_path), "plan.json was not written"
    with open(plan_path) as fh:
        plan = json.load(fh)

    assert field(plan, "adapter_type") == adapter
    steps = field(plan, "steps")
    assert steps, "plan has no steps"

    read = SQLGLOT_DIALECT[adapter]
    failures = []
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
            failures.append(repr(sql) + ": " + str(exc))
            continue
        if not [p for p in parsed if p is not None]:
            failures.append(repr(sql) + ": parsed to nothing")
    assert not failures, "statements not parseable as " + read + ":\n" + "\n".join(failures)

    create_positions = {}
    for position, step in enumerate(steps):
        if field(step, "kind") != "create_table":
            continue
        name = step_entity(step)
        if name is not None and name not in create_positions:
            create_positions[name] = position

    assert "customer" in create_positions, "no create_table step for customer"
    assert "orders" in create_positions, "no create_table step for orders"
    assert create_positions["customer"] < create_positions["orders"], (
        "customer must be created before orders"
    )