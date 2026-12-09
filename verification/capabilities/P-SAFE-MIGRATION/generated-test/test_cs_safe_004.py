# hotdocs-criterion: sha256:f79014ac9eca1e663563b4c057390aa27a7a115d1984ef64ac1429bc866e3029
import json
import os
import uuid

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


DSN_VAR = "DMT_TEST_POSTGRES_DSN"


def write(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(text)


def model_text(upper):
    return (
        "version: 1\n"
        + "entities:\n"
        + "  - name: time_entry\n"
        + "    columns:\n"
        + "      - name: id\n"
        + "        type: bigint\n"
        + "        primary_key: true\n"
        + "      - name: hours\n"
        + "        type: integer\n"
        + "    checks:\n"
        + "      - expression: "
        + json.dumps("hours > 0 and hours <= " + str(upper))
        + "\n"
    )


def make_project(project_dir, dsn, schema):
    write(
        os.path.join(project_dir, "dmt_project.yml"),
        "name: shop\nconfig-version: 1\n",
    )
    write(
        os.path.join(project_dir, "profiles.yml"),
        "shop:\n"
        + "  target: dev\n"
        + "  outputs:\n"
        + "    dev:\n"
        + "      type: postgres\n"
        + "      dsn: " + json.dumps(dsn) + "\n"
        + "      schema: " + json.dumps(schema) + "\n",
    )
    write(os.path.join(project_dir, "models", "time_entry.yml"), model_text(24))


def run(verb, args, project_dir, capfd):
    capfd.readouterr()
    argv = [verb] + list(args) + [
        "--project-dir", project_dir, "--profiles-dir", project_dir,
    ]
    code = deploy_task.main(argv)
    captured = capfd.readouterr()
    return code, captured.out + captured.err


def test_cs_safe_004_preflight_refuses_check_violated_by_existing_rows(tmp_path, capfd):
    dsn = os.environ.get(DSN_VAR)
    if not dsn:
        pytest.skip(DSN_VAR + " is not set")
    psycopg = pytest.importorskip("psycopg")

    schema = "dmt_cs_safe_004_" + uuid.uuid4().hex[:12]
    project_dir = str(tmp_path / "project")
    make_project(project_dir, dsn, schema)

    conn = psycopg.connect(dsn, autocommit=True)
    try:
        qualified = '"' + schema + '".time_entry'

        code, out = run("apply", [], project_dir, capfd)
        assert code == 0, out

        conn.execute("INSERT INTO " + qualified + " (id, hours) VALUES (1, 22)")

        write(os.path.join(project_dir, "models", "time_entry.yml"), model_text(20))

        plan_code, plan_out = run("plan", ["--preflight"], project_dir, capfd)
        assert plan_code == 1, plan_out
        assert "1 existing rows violate" in plan_out, plan_out

        apply_code, apply_out = run("apply", ["--preflight"], project_dir, capfd)
        assert apply_code == 2, apply_out

        # Nothing applied: the old check (hours <= 24) is still the only one,
        # so a row with hours 23 is accepted.
        conn.execute("INSERT INTO " + qualified + " (id, hours) VALUES (2, 23)")
        rows = conn.execute(
            "SELECT id, hours FROM " + qualified + " ORDER BY id"
        ).fetchall()
        assert [tuple(r) for r in rows] == [(1, 22), (2, 23)]
    finally:
        try:
            conn.execute('DROP SCHEMA IF EXISTS "' + schema + '" CASCADE')
        finally:
            conn.close()