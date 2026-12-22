# hotdocs-criterion: sha256:b69ce8d4c04778873089e1ac15085dc06d5ad9666768b69150cd5059fbeeb0e5
"""CS-SAFE-003: a changed entity check is planned so the reader sees the new
expression and the old one, and no "-- [" line of the plan appears twice."""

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


def yaml_str(value):
    # A JSON string is a valid YAML double-quoted scalar.
    return json.dumps(value)


def write_project(project_dir, output_lines, check_expression):
    (project_dir / "dmt_project.yml").write_text(
        "name: shop\n" + "config-version: 1\n"
    )
    profiles = (
        "shop:\n"
        + "  target: dev\n"
        + "  outputs:\n"
        + "    dev:\n"
        + "".join("      " + line + "\n" for line in output_lines)
    )
    (project_dir / "profiles.yml").write_text(profiles)
    write_model(project_dir, check_expression)


def write_model(project_dir, check_expression):
    models = project_dir / "models"
    models.mkdir(exist_ok=True)
    model = (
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
        + "      - expression: " + yaml_str(check_expression) + "\n"
    )
    (models / "time_entry.yml").write_text(model)


def run(capfd, project_dir, verb, *args):
    capfd.readouterr()
    argv = [verb] + list(args) + [
        "--project-dir", str(project_dir),
        "--profiles-dir", str(project_dir),
    ]
    code = deploy_task.main(argv)
    captured = capfd.readouterr()
    return code, captured.out + captured.err


@pytest.fixture(params=["duckdb", "postgres"])
def project(request, tmp_path):
    project_dir = tmp_path / "project"
    project_dir.mkdir()
    if request.param == "duckdb":
        output_lines = [
            "type: duckdb",
            "path: " + yaml_str(str((project_dir / "dev.duckdb").resolve())),
            "schema: main",
        ]
        write_project(project_dir, output_lines, "hours > 0 and hours <= 24")
        yield project_dir
        return

    dsn = os.environ.get("DMT_TEST_POSTGRES_DSN")
    if not dsn:
        pytest.skip("DMT_TEST_POSTGRES_DSN is not set")
    psycopg = pytest.importorskip("psycopg")
    schema = "dmt_cs_safe_003_" + uuid.uuid4().hex[:12]
    output_lines = [
        "type: postgres",
        "dsn: " + yaml_str(dsn),
        "schema: " + yaml_str(schema),
    ]
    write_project(project_dir, output_lines, "hours > 0 and hours <= 24")
    try:
        yield project_dir
    finally:
        with psycopg.connect(dsn, autocommit=True) as conn:
            conn.execute('DROP SCHEMA IF EXISTS "' + schema + '" CASCADE')


def test_cs_safe_003_changed_check_shows_new_and_old(project, capfd):
    code, out = run(capfd, project, "apply")
    assert code == 0, out
    assert "Converged" in out, out

    code, out = run(capfd, project, "plan", "--detailed-exitcode")
    assert code == 0, out

    write_model(project, "hours > 0 and hours <= 20")

    code, out = run(capfd, project, "plan", "--detailed-exitcode")
    assert code == 2, out

    step_lines = [line for line in out.splitlines() if line.startswith("-- [")]
    assert any("20" in line for line in step_lines), out
    assert any("24" in line for line in step_lines), out

    seen = set()
    duplicates = []
    for line in step_lines:
        if line in seen:
            duplicates.append(line)
        seen.add(line)
    assert not duplicates, "repeated plan lines: " + repr(duplicates) + "\n" + out