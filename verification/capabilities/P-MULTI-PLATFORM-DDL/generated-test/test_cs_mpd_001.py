# hotdocs-criterion: sha256:76216497d54591095e27c687b80723e666dcd8243c87b0764674534bd49c7743
"""CS-MPD-001: one model plans offline on every adapter type.

Given a project with entities "customer" and "orders" (orders references
customer) and a profile with one target for each of the ten adapter types,
when "dmt plan --offline --target <t>" runs for each target, then every run
exits 0, every rendered statement parses with sqlglot in that target's
dialect (except synapse and fabric CREATE TABLE statements containing
NOT ENFORCED), and "customer" is created before "orders".
"""

import json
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


def write_project(project_dir):
    project_dir = Path(project_dir)
    (project_dir / "dmt_project.yml").write_text(
        "name: shop\nconfig-version: 1\n", encoding="utf-8"
    )

    lines = ["shop:", "  target: dev", "  outputs:"]
    lines.append("    dev:")
    lines.append("      type: duckdb")
    lines.append("      path: " + json.dumps(str(project_dir / "dev.duckdb")))
    lines.append("      schema: main")
    for adapter in ADAPTERS:
        lines.append("    " + adapter + ":")
        lines.append("      type: " + adapter)
        if adapter == "duckdb":
            lines.append(
                "      path: " + json.dumps(str(project_dir / "offline.duckdb"))
            )
        lines.append("      schema: main")
    (project_dir / "profiles.yml").write_text(
        "\n".join(lines) + "\n", encoding="utf-8"
    )

    models = project_dir / "models"
    models.mkdir()
    model = (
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
    (models / "shop.yml").write_text(model, encoding="utf-8")


def entity_name_of(step):
    for key in ("relation_key", "unique_id"):
        try:
            value = field(step, key)
        except (KeyError, AttributeError):
            value = None
        if value:
            return str(value).split(".")[-1]
    return None


@pytest.mark.parametrize("adapter", ADAPTERS)
def test_offline_plan_renders_parseable_ddl_for_every_adapter(
    adapter, tmp_path, capsys
):
    project_dir = tmp_path / "project"
    project_dir.mkdir()
    write_project(project_dir)

    code = deploy_task.main(
        [
            "plan",
            "--offline",
            "--target",
            adapter,
            "--project-dir",
            str(project_dir),
            "--profiles-dir",
            str(project_dir),
        ]
    )
    out = capsys.readouterr()
    assert code == 0, (
        "plan --offline --target " + adapter + " exited " + repr(code)
        + "\nstdout:\n" + out.out + "\nstderr:\n" + out.err
    )

    plan_path = project_dir / "target" / "plan.json"
    assert plan_path.is_file(), "plan.json was not written for " + adapter
    plan = json.loads(plan_path.read_text(encoding="utf-8"))
    steps = field(plan, "steps")
    assert steps, "plan for " + adapter + " has no steps"

    read = SQLGLOT_DIALECT[adapter]
    failures = []
    for step in steps:
        sql = field(step, "sql")
        if not sql or not str(sql).strip():
            continue
        sql = str(sql)
        if (
            adapter in ("synapse", "fabric")
            and sql.lstrip().upper().startswith("CREATE TABLE")
            and "NOT ENFORCED" in sql.upper()
        ):
            continue  # R-TSQL-008: sqlglot cannot parse these
        try:
            parsed = sqlglot.parse(sql, read=read)
        except Exception as exc:  # noqa: BLE001
            failures.append(sql + "\n  -> " + str(exc))
            continue
        if not [p for p in parsed if p is not None]:
            failures.append(sql + "\n  -> parsed to nothing")
    assert not failures, (
        "statements for " + adapter + " that sqlglot (" + read
        + ") cannot parse:\n" + "\n".join(failures)
    )

    create_positions = {}
    for position, step in enumerate(steps):
        if field(step, "kind") != "create_table":
            continue
        name = entity_name_of(step)
        if name is not None and name not in create_positions:
            create_positions[name] = position
    assert "customer" in create_positions, (
        "no create_table step for customer on " + adapter
    )
    assert "orders" in create_positions, (
        "no create_table step for orders on " + adapter
    )
    assert create_positions["customer"] < create_positions["orders"], (
        "customer must be created before orders on " + adapter
    )