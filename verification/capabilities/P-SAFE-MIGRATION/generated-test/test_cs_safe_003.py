# hotdocs-criterion: sha256:c76dadab465f319106767234524290e6cd86dbed4e5cde6dbc26308e9717ad55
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


def _write(path, text):
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(text)


def _write_project(project_dir):
    _write(
        os.path.join(project_dir, "dmt_project.yml"),
        "name: shop\n" + "config-version: 1\n",
    )


def _write_profiles(project_dir, output_lines):
    text = (
        "shop:\n"
        + "  target: dev\n"
        + "  outputs:\n"
        + "    dev:\n"
    )
    for line in output_lines:
        text += "      " + line + "\n"
    _write(os.path.join(project_dir, "profiles.yml"), text)


def _write_model(project_dir, expression):
    models = os.path.join(project_dir, "models")
    os.makedirs(models, exist_ok=True)
    text = (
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
        + "      - expression: " + repr(expression) + "\n"
    )
    _write(os.path.join(models, "time_entry.yml"), text)


def _run(capfd, verb_args, project_dir):
    capfd.readouterr()
    argv = list(verb_args) + [
        "--project-dir", project_dir,
        "--profiles-dir", project_dir,
    ]
    code = deploy_task.main(argv)
    captured = capfd.readouterr()
    return code, (captured.out or "") + "\n" + (captured.err or "")


def _scenario(capfd, project_dir):
    _write_project(project_dir)
    _write_model(project_dir, "hours > 0 and hours <= 24")

    code, out = _run(capfd, ["apply"], project_dir)
    assert code == 0, out
    assert "Converged" in out, out

    code, out = _run(capfd, ["plan", "--detailed-exitcode"], project_dir)
    assert code == 0, out

    _write_model(project_dir, "hours > 0 and hours <= 20")

    code, out = _run(capfd, ["plan", "--detailed-exitcode"], project_dir)
    assert code == 2, out

    step_lines = [ln for ln in out.splitlines() if ln.startswith("-- [")]
    assert step_lines, out
    assert any("20" in ln for ln in step_lines), out
    assert any("24" in ln for ln in step_lines), out
    assert len(step_lines) == len(set(step_lines)), out


def test_cs_safe_003_duckdb(tmp_path, capfd):
    project_dir = str(tmp_path.resolve())
    db_path = os.path.join(project_dir, "dev.duckdb")
    _write_profiles(
        project_dir,
        [
            "type: duckdb",
            "path: " + repr(db_path),
            "schema: main",
        ],
    )
    _scenario(capfd, project_dir)


def test_cs_safe_003_postgres(tmp_path, capfd):
    dsn = os.environ.get("DMT_TEST_POSTGRES_DSN")
    if not dsn:
        pytest.skip("DMT_TEST_POSTGRES_DSN is not set")
    psycopg = pytest.importorskip("psycopg")
    project_dir = str(tmp_path.resolve())
    schema = "dmt_cs_safe_003_" + uuid.uuid4().hex[:12]
    _write_profiles(
        project_dir,
        [
            "type: postgres",
            "dsn: " + repr(dsn),
            "schema: " + repr(schema),
        ],
    )
    try:
        _scenario(capfd, project_dir)
    finally:
        try:
            with psycopg.connect(dsn, autocommit=True) as conn:
                conn.execute('DROP SCHEMA IF EXISTS "' + schema + '" CASCADE')
        except Exception:
            pass