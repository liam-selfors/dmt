# hotdocs-criterion: sha256:2bb6e9182c6af74b72d97c43a6776da76a62cfe64580edbbea58e5171e9ef656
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


OLD_CHECK = "hours > 0 and hours <= 24"
NEW_CHECK = "hours > 0 and hours <= 20"


def _model_text(check_expression):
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
        + "      - expression: " + repr(check_expression) + "\n"
    )


def _write_project(project_dir, output_lines):
    with open(os.path.join(project_dir, "dmt_project.yml"), "w") as fh:
        fh.write("name: shop\nconfig-version: 1\n")
    profiles = (
        "shop:\n"
        + "  target: dev\n"
        + "  outputs:\n"
        + "    dev:\n"
        + "".join("      " + line + "\n" for line in output_lines)
    )
    with open(os.path.join(project_dir, "profiles.yml"), "w") as fh:
        fh.write(profiles)
    os.makedirs(os.path.join(project_dir, "models"), exist_ok=True)
    with open(os.path.join(project_dir, "models", "time_entry.yml"), "w") as fh:
        fh.write(_model_text(OLD_CHECK))


def _set_check(project_dir, check_expression):
    with open(os.path.join(project_dir, "models", "time_entry.yml"), "w") as fh:
        fh.write(_model_text(check_expression))


def _run(capfd, project_dir, verb, *args):
    capfd.readouterr()
    argv = [verb] + list(args) + [
        "--project-dir", project_dir,
        "--profiles-dir", project_dir,
    ]
    code = deploy_task.main(argv)
    captured = capfd.readouterr()
    return code, (captured.out or "") + (captured.err or "")


def _drop_postgres_schema(dsn, schema):
    import psycopg

    with psycopg.connect(dsn, autocommit=True) as conn:
        conn.execute('DROP SCHEMA IF EXISTS "' + schema.replace('"', '""') + '" CASCADE')


@pytest.mark.parametrize("adapter", ["duckdb", "postgres"])
def test_cs_safe_003_changed_check_shows_new_and_old(adapter, tmp_path, capfd):
    project_dir = str(tmp_path.resolve())
    schema = None
    dsn = None
    if adapter == "duckdb":
        output_lines = [
            "type: duckdb",
            "path: " + repr(os.path.join(project_dir, "dev.duckdb")),
            "schema: main",
        ]
    else:
        dsn = os.environ.get("DMT_TEST_POSTGRES_DSN")
        if not dsn:
            pytest.skip("DMT_TEST_POSTGRES_DSN is not set")
        schema = "dmt_cs_safe_003_" + uuid.uuid4().hex[:12]
        output_lines = [
            "type: postgres",
            "dsn: " + repr(dsn),
            "schema: " + schema,
        ]
    _write_project(project_dir, output_lines)

    try:
        apply_code, apply_out = _run(capfd, project_dir, "apply")
        assert apply_code == 0, apply_out
        assert "Converged" in apply_out, apply_out

        plan1_code, plan1_out = _run(capfd, project_dir, "plan", "--detailed-exitcode")
        assert plan1_code == 0, plan1_out

        _set_check(project_dir, NEW_CHECK)

        plan2_code, plan2_out = _run(capfd, project_dir, "plan", "--detailed-exitcode")
        assert plan2_code == 2, plan2_out

        step_lines = [
            line.rstrip("\r\n").rstrip()
            for line in plan2_out.splitlines()
            if line.startswith("-- [")
        ]
        assert step_lines, plan2_out
        assert any("20" in line for line in step_lines), plan2_out
        assert any("24" in line for line in step_lines), plan2_out

        seen = set()
        duplicates = []
        for line in step_lines:
            if line in seen:
                duplicates.append(line)
            seen.add(line)
        assert not duplicates, "repeated step lines: " + repr(duplicates) + "\n" + plan2_out
    finally:
        if adapter == "postgres" and schema is not None:
            _drop_postgres_schema(dsn, schema)