# hotdocs-criterion: sha256:eccb536b3551885e98b975f8a4207d96433f4ff0f3152caf0449ffe281d3e601
"""CS-MPD-001: one model plans offline to every adapter type.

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


def write_project(project_dir):
    project_dir = Path(project_dir)
    (project_dir / "dmt_project.yml").write_text(
        "name: shop\n" "config-version: 1\n", encoding="utf-8"
    )
    duckdb_path = str((project_dir / "dev.duckdb").resolve())
    lines = ["shop:", "  target: duckdb", "  outputs:"]
    for adapter in ADAPTERS:
        lines.append("    " + adapter + ":")
        lines.append("      type: " + adapter)
        if adapter == "duckdb":
            lines.append("      path: " + json.dumps(duckdb_path))
        lines.append("      schema: main")
    (project_dir / "profiles.yml").write_text(
        "\n".join(lines) + "\n", encoding="utf-8"
    )
    models = project_dir / "models"
    models.mkdir()
    (models / "shop.yml").write_text(MODEL_YML, encoding="utf-8")


def is_exempt(adapter, sql):
    if adapter not in ("synapse", "fabric"):
        return False
    text = sql.lstrip().upper()
    return text.startswith("CREATE TABLE") and "NOT ENFORCED" in text


def entity_name(step):
    unique_id = field(step, "unique_id") or ""
    relation_key = field(step, "relation_key") or ""
    for candidate in (unique_id, relation_key):
        last = candidate.split(".")[-1].strip('"`[]').lower()
        if last in ("customer", "orders"):
            return last
    return None


@pytest.mark.parametrize("adapter", ADAPTERS)
def test_offline_plan_renders_parseable_ordered_ddl(tmp_path, adapter, capsys):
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
    assert plan_path.is_file(), "plan.json was not written for " + adapter
    plan = json.loads(plan_path.read_text(encoding="utf-8"))
    steps = field(plan, "steps")
    assert steps, "plan for " + adapter + " has no steps"

    dialect = SQLGLOT_DIALECT[adapter]
    parsed = 0
    for step in steps:
        sql = field(step, "sql")
        if not sql or not sql.strip():
            continue
        if is_exempt(adapter, sql):
            continue
        try:
            sqlglot.parse(sql, read=dialect)
        except Exception as exc:  # noqa: BLE001
            pytest.fail(
                "statement for " + adapter + " does not parse with sqlglot ("
                + dialect + "): " + repr(sql) + "\n" + str(exc)
            )
        parsed += 1
    assert parsed > 0 or adapter in ("synapse", "fabric")

    create_positions = {}
    for position, step in enumerate(steps):
        if field(step, "kind") != "create_table":
            continue
        name = entity_name(step)
        if name is not None and name not in create_positions:
            create_positions[name] = position
    assert "customer" in create_positions, (
        "no create_table step for customer on " + adapter
    )
    assert "orders" in create_positions, (
        "no create_table step for orders on " + adapter
    )
    assert create_positions["customer"] < create_positions["orders"], (
        "orders is created before customer on " + adapter
    )