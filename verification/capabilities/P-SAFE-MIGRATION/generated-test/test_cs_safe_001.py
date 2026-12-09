# hotdocs-criterion: sha256:5ab501a13808798b5c84d0f111b36a139ca4f1919444e2da5b2d6b520d224880
import json
from pathlib import Path

import pytest

import catalog_introspector
import conformance_task
import connectors
import dependency_graph
import deploy_executor
import deploy_task
import dialect_bigquery
import dialect_databricks
import dialect_duckdb
import dialect_oracle
import dialect_postgres
import dialect_redshift
import dialect_snowflake
import dialect_tsql
import diff_engine
import migration_planner
import type_system


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _write_project(project_dir):
    project_dir = Path(project_dir)
    (project_dir / "dmt_project.yml").write_text(
        "name: shop\n" + "config-version: 1\n"
    )
    db_path = str((project_dir / "dev.duckdb").resolve())
    (project_dir / "profiles.yml").write_text(
        "shop:\n"
        + "  target: dev\n"
        + "  outputs:\n"
        + "    dev:\n"
        + "      type: duckdb\n"
        + "      path: " + json.dumps(db_path) + "\n"
        + "      schema: main\n"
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
        + "        nullable: false\n"
        + "  - name: orders\n"
        + "    columns:\n"
        + "      - name: id\n"
        + "        type: bigint\n"
        + "        primary_key: true\n"
        + "      - name: customer_id\n"
        + "        type: bigint\n"
        + "        references: \"ref('customer')\"\n"
        + "      - name: amount\n"
        + "        type: \"decimal(12,2)\"\n"
    )
    return db_path


def _run(verb, project_dir, *args):
    argv = [verb] + list(args) + [
        "--project-dir", str(project_dir),
        "--profiles-dir", str(project_dir),
    ]
    return deploy_task.main(argv)


def test_cs_safe_001_apply_then_plan_is_empty(tmp_path, capsys):
    duckdb = pytest.importorskip("duckdb")
    project_dir = tmp_path / "proj"
    project_dir.mkdir()
    db_path = _write_project(project_dir)

    apply_code = _run("apply", project_dir)
    apply_out = capsys.readouterr()
    assert apply_code == 0, (
        "apply exited " + repr(apply_code) + "\nstdout:\n" + apply_out.out
        + "\nstderr:\n" + apply_out.err
    )

    plan_json = project_dir / "target" / "plan.json"
    if plan_json.exists():
        plan_json.unlink()

    plan_code = _run("plan", project_dir)
    plan_out = capsys.readouterr()
    assert plan_code == 0, (
        "plan exited " + repr(plan_code) + "\nstdout:\n" + plan_out.out
        + "\nstderr:\n" + plan_out.err
    )

    assert plan_json.is_file(), "second plan did not write target/plan.json"
    data = json.loads(plan_json.read_text())
    steps = field(data, "steps")
    assert steps == [], (
        "second plan has steps: " + repr(steps) + "\nstdout:\n" + plan_out.out
    )

    # The detailed exit code agrees: no changes means exit 0.
    detailed_code = _run("plan", project_dir, "--detailed-exitcode")
    detailed_out = capsys.readouterr()
    assert detailed_code == 0, (
        "plan --detailed-exitcode exited " + repr(detailed_code)
        + "\nstdout:\n" + detailed_out.out + "\nstderr:\n" + detailed_out.err
    )

    con = duckdb.connect(database=db_path)
    try:
        rows = con.execute(
            "SELECT lower(table_name) FROM information_schema.tables "
            "WHERE lower(table_schema) = 'main'"
        ).fetchall()
    finally:
        con.close()
    tables = {r[0] for r in rows}
    assert "customer" in tables, "customer table missing: " + repr(sorted(tables))
    assert "orders" in tables, "orders table missing: " + repr(sorted(tables))