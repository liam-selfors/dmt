# hotdocs-criterion: sha256:60cc67a72f74f48e2277ccfaff4019b2ebd2ddd943daffb85603dce34a68985c
"""CS-SAFE-001: apply to an empty duckdb database creates both tables and a
second plan contains no steps."""

import json
import os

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


MODEL = (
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
    "        references: \"ref('customer')\"\n"
    "      - name: amount\n"
    "        type: \"decimal(12,2)\"\n"
)


def _write_project(project_dir):
    db_path = os.path.join(project_dir, "dev.duckdb")
    with open(os.path.join(project_dir, "dmt_project.yml"), "w") as fh:
        fh.write("name: shop\nconfig-version: 1\n")
    with open(os.path.join(project_dir, "profiles.yml"), "w") as fh:
        fh.write(
            "shop:\n"
            "  target: dev\n"
            "  outputs:\n"
            "    dev:\n"
            "      type: duckdb\n"
            "      path: " + repr(db_path) + "\n"
            "      schema: main\n"
        )
    os.makedirs(os.path.join(project_dir, "models"))
    with open(os.path.join(project_dir, "models", "shop.yml"), "w") as fh:
        fh.write(MODEL)
    return db_path


def _run(verb, project_dir, *args):
    argv = [verb] + list(args) + [
        "--project-dir", project_dir, "--profiles-dir", project_dir,
    ]
    return deploy_task.main(argv)


def test_cs_safe_001_apply_then_plan_is_empty(tmp_path, capsys):
    duckdb = pytest.importorskip("duckdb")
    project_dir = str(tmp_path)
    db_path = _write_project(project_dir)

    # An empty database file.
    duckdb.connect(database=db_path).close()

    rc = _run("apply", project_dir)
    out = capsys.readouterr()
    assert rc == 0, "apply exited " + repr(rc) + ":\n" + out.out + out.err

    con = duckdb.connect(database=db_path, read_only=True)
    try:
        rows = con.execute(
            "SELECT lower(table_name) FROM information_schema.tables "
            "WHERE lower(table_schema) = 'main'"
        ).fetchall()
    finally:
        con.close()
    tables = {r[0] for r in rows}
    assert "customer" in tables, tables
    assert "orders" in tables, tables

    plan_path = os.path.join(project_dir, "target", "plan.json")
    if os.path.exists(plan_path):
        os.remove(plan_path)

    rc = _run("plan", project_dir)
    out = capsys.readouterr()
    assert rc == 0, "plan exited " + repr(rc) + ":\n" + out.out + out.err

    assert os.path.isfile(plan_path), "plan did not write target/plan.json"
    with open(plan_path) as fh:
        plan = json.load(fh)
    steps = field(plan, "steps")
    assert steps == [], "second plan has steps: " + repr(steps)