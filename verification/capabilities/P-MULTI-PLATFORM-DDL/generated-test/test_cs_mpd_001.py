# hotdocs-criterion: sha256:a823e84b353ccf3c942bc82044d8003107a564f981da69cb76fdb4dcbc688aa6
"""CS-MPD-001: one model plans to every adapter type offline.

Given a project with entities "customer" and "orders" (orders references
customer) and a profile with one target for each of the ten adapter types,
when "dmt plan --offline --target <t>" runs for each target, then every run
exits 0, every rendered statement parses with sqlglot in that target's
dialect (except synapse and fabric CREATE TABLE statements containing
NOT ENFORCED, see R-TSQL-008), and "customer" is created before "orders".
"""

import json
from pathlib import Path

import pytest

import deploy_task

sqlglot = pytest.importorskip("sqlglot")


ADAPTER_TYPES = [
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
    project_dir = Path(project_dir)
    (project_dir / "dmt_project.yml").write_text(
        "name: shop\n" + "config-version: 1\n"
    )

    duckdb_path = str(project_dir.resolve() / "dev.duckdb")
    lines = [
        "shop:",
        "  target: dev",
        "  outputs:",
        "    dev:",
        "      type: duckdb",
        "      path: " + json.dumps(duckdb_path),
        "      schema: main",
    ]
    for adapter in ADAPTER_TYPES:
        lines.append("    " + adapter + ":")
        lines.append("      type: " + adapter)
        if adapter == "duckdb":
            lines.append("      path: " + json.dumps(duckdb_path))
        lines.append("      schema: main")
    (project_dir / "profiles.yml").write_text("\n".join(lines) + "\n")

    models = project_dir / "models"
    models.mkdir()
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
    (models / "shop.yml").write_text(model)


def is_tsql_not_enforced_create(adapter, sql):
    if adapter not in ("synapse", "fabric"):
        return False
    upper = sql.upper()
    return upper.lstrip().startswith("CREATE TABLE") and "NOT ENFORCED" in upper


@pytest.mark.parametrize("adapter", ADAPTER_TYPES)
def test_cs_mpd_001_offline_plan_for_every_adapter(adapter, tmp_path, capsys):
    project_dir = tmp_path / "project"
    project_dir.mkdir()
    write_project(project_dir)

    argv = [
        "plan",
        "--offline",
        "--target",
        adapter,
        "--project-dir",
        str(project_dir),
        "--profiles-dir",
        str(project_dir),
    ]
    code = deploy_task.main(argv)
    out = capsys.readouterr()
    assert code == 0, (
        "dmt plan --offline --target " + adapter + " exited " + repr(code)
        + "\nstdout:\n" + out.out + "\nstderr:\n" + out.err
    )

    plan_path = project_dir / "target" / "plan.json"
    assert plan_path.is_file(), "plan.json not written for " + adapter
    plan = json.loads(plan_path.read_text())
    steps = field(plan, "steps")
    assert steps, "plan for " + adapter + " has no steps"

    read = SQLGLOT_DIALECT[adapter]
    parse_failures = []
    for step in steps:
        sql = field(step, "sql")
        if not sql or not sql.strip():
            continue
        if is_tsql_not_enforced_create(adapter, sql):
            continue
        try:
            sqlglot.parse(sql, read=read)
        except Exception as exc:  # sqlglot ParseError / TokenError
            parse_failures.append(
                "step " + repr(field(step, "index")) + ": " + repr(sql)
                + " -> " + type(exc).__name__ + ": " + str(exc)
            )
    assert not parse_failures, (
        "statements that do not parse in sqlglot dialect " + read
        + " for " + adapter + ":\n" + "\n".join(parse_failures)
    )

    customer_pos = None
    orders_pos = None
    for pos, step in enumerate(steps):
        if field(step, "kind") != "create_table":
            continue
        unique_id = field(step, "unique_id")
        if unique_id == "entity.shop.customer" and customer_pos is None:
            customer_pos = pos
        elif unique_id == "entity.shop.orders" and orders_pos is None:
            orders_pos = pos
    assert customer_pos is not None, "no create_table step for customer on " + adapter
    assert orders_pos is not None, "no create_table step for orders on " + adapter
    assert customer_pos < orders_pos, (
        "orders is created before customer on " + adapter
    )