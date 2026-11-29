# hotdocs-criterion: sha256:f8b6f5d6423e153489ada6bcce2e1757fd2fffb9e10b5e5e63a97cccf88e53b6
"""CS-MPD-001: one model plans offline for all ten adapter types.

Every `dmt plan --offline --target <t>` run exits 0, every rendered
statement parses with sqlglot in that target's dialect (except synapse
and fabric CREATE TABLE statements containing NOT ENFORCED, see
R-TSQL-008), and "customer" is created before "orders".
"""

import json
from pathlib import Path

import pytest
import sqlglot

import deploy_task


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


MODEL_YML = (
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
)


def _write_project(project_dir):
    project_dir = Path(project_dir)
    (project_dir / "dmt_project.yml").write_text(
        "name: shop\n" + "config-version: 1\n", encoding="utf-8"
    )
    duckdb_path = json.dumps(str((project_dir / "dev.duckdb").resolve()))
    lines = [
        "shop:",
        "  target: dev",
        "  outputs:",
        "    dev:",
        "      type: duckdb",
        "      path: " + duckdb_path,
        "      schema: main",
    ]
    for adapter in ADAPTERS:
        lines.append("    " + adapter + ":")
        lines.append("      type: " + adapter)
        if adapter == "duckdb":
            lines.append("      path: " + duckdb_path)
        lines.append("      schema: main")
    (project_dir / "profiles.yml").write_text("\n".join(lines) + "\n", encoding="utf-8")
    models = project_dir / "models"
    models.mkdir()
    (models / "shop.yml").write_text(MODEL_YML, encoding="utf-8")
    return project_dir


@pytest.fixture
def project(tmp_path):
    project_dir = tmp_path / "shop"
    project_dir.mkdir()
    return _write_project(project_dir)


def _is_exempt(adapter, sql):
    if adapter not in ("synapse", "fabric"):
        return False
    upper = " ".join(sql.split()).upper()
    return upper.startswith("CREATE TABLE") and "NOT ENFORCED" in upper


@pytest.mark.parametrize("adapter", ADAPTERS)
def test_offline_plan_renders_parseable_ddl_in_dependency_order(project, adapter, capsys):
    plan_path = project / "target" / "plan.json"
    if plan_path.exists():
        plan_path.unlink()

    code = deploy_task.main(
        [
            "plan",
            "--offline",
            "--target",
            adapter,
            "--project-dir",
            str(project),
            "--profiles-dir",
            str(project),
        ]
    )
    captured = capsys.readouterr()
    output = captured.out + captured.err
    assert code == 0, "dmt plan --offline --target " + adapter + " exited " + repr(code) + ":\n" + output

    assert plan_path.is_file(), "no target/plan.json written for " + adapter + ":\n" + output
    plan = json.loads(plan_path.read_text(encoding="utf-8"))
    steps = field(plan, "steps")
    assert steps, "plan for " + adapter + " has no steps"

    read = SQLGLOT_DIALECT[adapter]
    for step in steps:
        sql = field(step, "sql")
        if not sql or not str(sql).strip():
            continue
        sql = str(sql)
        if _is_exempt(adapter, sql):
            continue
        try:
            parsed = sqlglot.parse(sql, read=read)
        except Exception as exc:  # sqlglot.errors.ParseError and friends
            pytest.fail(
                adapter + ": statement does not parse with sqlglot dialect "
                + repr(read) + ": " + repr(sql) + "\n" + repr(exc)
            )
        assert [p for p in parsed if p is not None], (
            adapter + ": sqlglot produced no statement for " + repr(sql)
        )

    create_positions = {}
    for pos, step in enumerate(steps):
        if field(step, "kind") != "create_table":
            continue
        uid = field(step, "unique_id")
        create_positions.setdefault(uid, pos)

    customer_uid = "entity.shop.customer"
    orders_uid = "entity.shop.orders"
    assert customer_uid in create_positions, (
        adapter + ": no create_table step for customer; steps: "
        + repr([field(s, "unique_id") for s in steps])
    )
    assert orders_uid in create_positions, (
        adapter + ": no create_table step for orders; steps: "
        + repr([field(s, "unique_id") for s in steps])
    )
    assert create_positions[customer_uid] < create_positions[orders_uid], (
        adapter + ": orders is created before customer"
    )