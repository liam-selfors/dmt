# hotdocs-criterion: sha256:e14e2fb9d65882c7e0a56cb531321a8ef079543c8867e01acd450106c265c487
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


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def write_project(project_dir):
    project_dir = Path(project_dir)
    (project_dir / "dmt_project.yml").write_text(
        "name: shop\n" + "config-version: 1\n"
    )

    lines = ["shop:", "  target: dev", "  outputs:"]
    for target_name, (adapter, _) in TARGETS.items():
        if adapter == "duckdb":
            db_path = str((project_dir / "dev.duckdb").resolve())
            lines.append(
                "    "
                + target_name
                + ": {type: duckdb, path: "
                + json.dumps(db_path)
                + ", schema: main}"
            )
        else:
            lines.append(
                "    " + target_name + ": {type: " + adapter + ", schema: main}"
            )
    (project_dir / "profiles.yml").write_text("\n".join(lines) + "\n")

    models = project_dir / "models"
    models.mkdir()
    model_text = (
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
        "      - name: ordered_on\n"
        "        type: date\n"
    )
    (models / "shop.yml").write_text(model_text)
    return project_dir


@pytest.fixture
def project(tmp_path):
    project_dir = tmp_path / "shop"
    project_dir.mkdir()
    return write_project(project_dir)


def _create_table_index(steps, entity_name):
    for position, step in enumerate(steps):
        if field(step, "kind") != "create_table":
            continue
        unique_id = field(step, "unique_id") or ""
        relation_key = field(step, "relation_key") or ""
        if unique_id == "entity.shop." + entity_name or relation_key.split(".")[-1].lower() == entity_name:
            return position
    return None


@pytest.mark.parametrize("target_name", list(TARGETS))
def test_offline_plan_renders_parseable_ddl_for_every_target(project, target_name, capsys):
    adapter, sqlglot_dialect = TARGETS[target_name]
    plan_path = project / "target" / "plan.json"
    if plan_path.exists():
        plan_path.unlink()

    code = deploy_task.main(
        [
            "plan",
            "--offline",
            "--target",
            target_name,
            "--project-dir",
            str(project),
            "--profiles-dir",
            str(project),
        ]
    )
    captured = capsys.readouterr()
    assert code == 0, (
        "dmt plan --offline --target " + target_name + " exited " + repr(code)
        + "\nstdout:\n" + captured.out + "\nstderr:\n" + captured.err
    )

    assert plan_path.is_file(), "plan did not write target/plan.json"
    plan = json.loads(plan_path.read_text())
    steps = field(plan, "steps")
    assert steps, "offline plan against an empty catalog has no steps"

    for step in steps:
        sql = field(step, "sql")
        assert isinstance(sql, str) and sql.strip(), "step without SQL: " + repr(step)
        if (
            adapter in ("synapse", "fabric")
            and sql.lstrip().upper().startswith("CREATE TABLE")
            and "NOT ENFORCED" in sql.upper()
        ):
            continue
        try:
            parsed = sqlglot.parse(sql, read=sqlglot_dialect)
        except Exception as exc:  # sqlglot.errors.ParseError and friends
            pytest.fail(
                "statement does not parse in " + sqlglot_dialect + " for target "
                + target_name + ": " + repr(sql) + "\n" + str(exc)
            )
        assert parsed and all(p is not None for p in parsed), (
            "statement parsed to nothing in " + sqlglot_dialect + ": " + repr(sql)
        )

    customer_at = _create_table_index(steps, "customer")
    orders_at = _create_table_index(steps, "orders")
    assert customer_at is not None, "no create_table step for customer"
    assert orders_at is not None, "no create_table step for orders"
    assert customer_at < orders_at, (
        "customer must be created before orders on " + target_name
    )