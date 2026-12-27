# hotdocs-criterion: sha256:720b949894b367f262de2e02de49af9b7844ba6dcf92f1bd2ba9d422e00836d3
import json
import os
import uuid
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


def model_text(check):
    return (
        "version: 1\n"
        "entities:\n"
        "  - name: time_entry\n"
        "    columns:\n"
        "      - name: id\n"
        "        type: bigint\n"
        "        primary_key: true\n"
        "      - name: hours\n"
        "        type: integer\n"
        "    checks:\n"
        "      - expression: " + json.dumps(check) + "\n"
    )


def write_project(project, output_yaml_lines, check):
    project.mkdir(parents=True, exist_ok=True)
    (project / "dmt_project.yml").write_text("name: shop\nconfig-version: 1\n")
    profiles = (
        "shop:\n"
        "  target: dev\n"
        "  outputs:\n"
        "    dev:\n"
    )
    for line in output_yaml_lines:
        profiles += "      " + line + "\n"
    (project / "profiles.yml").write_text(profiles)
    models = project / "models"
    models.mkdir(exist_ok=True)
    (models / "time_entry.yml").write_text(model_text(check))


def run(capfd, verb_args, project):
    capfd.readouterr()
    argv = list(verb_args) + [
        "--project-dir", str(project),
        "--profiles-dir", str(project),
    ]
    code = deploy_task.main(argv)
    captured = capfd.readouterr()
    return code, captured.out + captured.err


def step_lines(output):
    return [line for line in output.splitlines() if line.startswith("-- [")]


@pytest.fixture(params=["duckdb", "postgres"])
def target(request, tmp_path):
    project = tmp_path / "project"
    if request.param == "duckdb":
        lines = [
            "type: duckdb",
            "path: " + json.dumps(str(project / "dev.duckdb")),
            "schema: main",
        ]
        yield project, lines
        return
    dsn = os.environ.get("DMT_TEST_POSTGRES_DSN")
    if not dsn:
        pytest.skip("DMT_TEST_POSTGRES_DSN is not set")
    schema = "dmt_t_" + uuid.uuid4().hex[:16]
    lines = [
        "type: postgres",
        "dsn: " + json.dumps(dsn),
        "schema: " + schema,
    ]
    try:
        yield project, lines
    finally:
        try:
            import psycopg

            with psycopg.connect(dsn, autocommit=True) as conn:
                conn.execute('DROP SCHEMA IF EXISTS "' + schema + '" CASCADE')
        except Exception:
            pass


def test_cs_safe_003_changed_check_shows_new_and_old(target, capfd):
    project, lines = target
    write_project(project, lines, "hours > 0 and hours <= 24")

    code, out = run(capfd, ["apply"], project)
    assert code == 0, out
    assert "Converged" in out, out

    code, out = run(capfd, ["plan", "--detailed-exitcode"], project)
    assert code == 0, out

    (project / "models" / "time_entry.yml").write_text(
        model_text("hours > 0 and hours <= 20")
    )

    code, out = run(capfd, ["plan", "--detailed-exitcode"], project)
    assert code == 2, out

    steps = step_lines(out)
    assert any("20" in line for line in steps), out
    assert any("24" in line for line in steps), out

    seen = set()
    for line in steps:
        assert line not in seen, "duplicated step line: " + repr(line) + "\n" + out
        seen.add(line)