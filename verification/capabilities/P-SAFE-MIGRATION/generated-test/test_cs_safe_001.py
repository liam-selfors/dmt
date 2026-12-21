# hotdocs-criterion: sha256:f853fbdc9bd5a183bbd6a2c9da7ff92d48953ac244de13c1608bf30c297243a3
"""CS-SAFE-001: apply to an empty duckdb database, then a second plan has no steps."""

import json
import os
from pathlib import Path

import pytest

import catalog_introspector  # noqa: F401
import conformance_task  # noqa: F401
import connectors  # noqa: F401
import dependency_graph  # noqa: F401
import deploy_executor  # noqa: F401
import deploy_task
import dialect_bigquery  # noqa: F401
import dialect_databricks  # noqa: F401
import dialect_duckdb  # noqa: F401
import dialect_oracle  # noqa: F401
import dialect_postgres  # noqa: F401
import dialect_redshift  # noqa: F401
import dialect_snowflake  # noqa: F401
import dialect_tsql  # noqa: F401
import diff_engine  # noqa: F401
import migration_planner  # noqa: F401
import type_system  # noqa: F401


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def yaml_single_quoted(text):
    return "'" + text.replace("'", "''") + "'"


def write_project(project_dir):
    project_dir = Path(project_dir)
    (project_dir / "dmt_project.yml").write_text(
        "name: shop\n" + "config-version: 1\n", encoding="utf-8"
    )
    db_path = str(project_dir / "dev.duckdb")
    (project_dir / "profiles.yml").write_text(
        "shop:\n"
        + "  target: dev\n"
        + "  outputs:\n"
        + "    dev:\n"
        + "      type: duckdb\n"
        + "      path: " + yaml_single_quoted(db_path) + "\n"
        + "      schema: main\n",
        encoding="utf-8",
    )
    models = project_dir / "models"
    models.mkdir()
    (models / "shop.yml").write_text(
        "version: 1\n"
        + "entities:\n"
        + "  - name: customer\n"
        + "    columns:\n"
        + "      - name: id\n"
        + "        type: bigint\n"
        + "        primary_key: true\n"
        + "      - name: email\n"
        + "        type: string(320)\n"
        + "  - name: orders\n"
        + "    columns:\n"
        + "      - name: id\n"
        + "        type: bigint\n"
        + "        primary_key: true\n"
        + "      - name: customer_id\n"
        + "        type: bigint\n"
        + "        references: \"ref('customer')\"\n"
        + "      - name: amount\n"
        + "        type: \"decimal(12,2)\"\n",
        encoding="utf-8",
    )
    return db_path


def run(verb, project_dir, capsys, *args):
    argv = [verb] + list(args) + [
        "--project-dir", str(project_dir),
        "--profiles-dir", str(project_dir),
    ]
    code = deploy_task.main(argv)
    captured = capsys.readouterr()
    return code, captured.out + captured.err


def test_cs_safe_001_apply_then_plan_is_empty(tmp_path, capsys):
    duckdb = pytest.importorskip("duckdb")

    project_dir = tmp_path / "project"
    project_dir.mkdir()
    db_path = write_project(project_dir)

    # An empty database file.
    con = duckdb.connect(db_path)
    con.close()
    assert os.path.isfile(db_path)

    apply_code, apply_output = run("apply", project_dir, capsys)
    assert apply_code == 0, apply_output

    con = duckdb.connect(db_path, read_only=True)
    try:
        rows = con.execute(
            "SELECT lower(table_name) FROM information_schema.tables "
            "WHERE lower(table_schema) = 'main' "
            "AND lower(table_name) IN ('customer', 'orders')"
        ).fetchall()
    finally:
        con.close()
    tables = {r[0] for r in rows}
    assert tables == {"customer", "orders"}, (tables, apply_output)

    plan_json = project_dir / "target" / "plan.json"
    if plan_json.exists():
        plan_json.unlink()

    plan_code, plan_output = run("plan", project_dir, capsys)
    assert plan_code == 0, plan_output

    assert plan_json.is_file(), plan_output
    plan = json.loads(plan_json.read_text(encoding="utf-8"))
    steps = field(plan, "steps")
    assert steps == [], (steps, plan_output)