# hotdocs-criterion: sha256:18814f2fd7f8f4850d6b0382c30756d77da1cbbc637f2c5bd9caa7a98da49f18
"""CS-SAFE-009 (P-SAFE-MIGRATION): names longer than PostgreSQL's 63-character
identifier limit converge.

Given a postgres target and a project with entity "stake" (columns id bigint
primary key, closed_by_side_of_the_user string(4) and
closed_popularity_of_the_subject bigint), an index without a name on
[closed_by_side_of_the_user, closed_popularity_of_the_subject], and a check
named "ck_stake_" followed by 60 letters x, "id > 0"
When "dmt apply" runs, then "dmt plan --detailed-exitcode"
Then the apply exits 0 and its output contains "Converged", and the plan
exits 0, though PostgreSQL keeps only the first 63 characters of both names
(issue #38).
"""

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
CHECK_NAME = "ck_stake_" + ("x" * 60)


def _ystr(value):
    # A JSON string is a valid YAML double-quoted scalar.
    return json.dumps(value)


def _write(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def _write_project(project_dir, dsn, schema):
    _write(
        project_dir / "dmt_project.yml",
        "name: shop\n"
        "config-version: 1\n",
    )
    _write(
        project_dir / "profiles.yml",
        "shop:\n"
        "  target: dev\n"
        "  outputs:\n"
        "    dev:\n"
        "      type: postgres\n"
        "      dsn: " + _ystr(dsn) + "\n"
        "      schema: " + _ystr(schema) + "\n",
    )
    _write(
        project_dir / "models" / "stake.yml",
        "version: 1\n"
        "entities:\n"
        "  - name: stake\n"
        "    columns:\n"
        "      - name: id\n"
        "        type: bigint\n"
        "        primary_key: true\n"
        "      - name: closed_by_side_of_the_user\n"
        "        type: string(4)\n"
        "      - name: closed_popularity_of_the_subject\n"
        "        type: bigint\n"
        "    indexes:\n"
        "      - columns: [closed_by_side_of_the_user, closed_popularity_of_the_subject]\n"
        "    checks:\n"
        "      - name: " + _ystr(CHECK_NAME) + "\n"
        "        expression: " + _ystr("id > 0") + "\n",
    )


def _run(capfd, project_dir, *args):
    capfd.readouterr()
    argv = list(args) + [
        "--project-dir",
        str(project_dir),
        "--profiles-dir",
        str(project_dir),
    ]
    code = deploy_task.main(argv)
    captured = capfd.readouterr()
    return code, captured.out + captured.err


@pytest.fixture
def pg_schema():
    dsn = os.environ.get(DSN_VAR)
    if not dsn:
        pytest.skip(DSN_VAR + " is not set")
    psycopg = pytest.importorskip("psycopg")
    schema = "dmt_cs_safe_009_" + uuid.uuid4().hex[:12]
    try:
        yield dsn, schema
    finally:
        with psycopg.connect(dsn, autocommit=True) as conn:
            conn.execute('DROP SCHEMA IF EXISTS "' + schema + '" CASCADE')


def test_cs_safe_009_names_longer_than_63_characters_converge(tmp_path, capfd, pg_schema):
    dsn, schema = pg_schema
    project_dir = tmp_path / "project"
    project_dir.mkdir()
    _write_project(project_dir, dsn, schema)

    apply_code, apply_out = _run(capfd, project_dir, "apply")
    assert apply_code == 0, apply_out
    assert "Converged" in apply_out, apply_out

    plan_code, plan_out = _run(capfd, project_dir, "plan", "--detailed-exitcode")
    assert plan_code == 0, plan_out

    # PostgreSQL keeps only the first 63 characters of the check's name.
    import psycopg

    with psycopg.connect(dsn, autocommit=True) as conn:
        rows = conn.execute(
            "SELECT c.conname FROM pg_constraint c "
            "JOIN pg_class t ON t.oid = c.conrelid "
            "JOIN pg_namespace n ON n.oid = t.relnamespace "
            "WHERE n.nspname = %s AND t.relname = %s AND c.contype = 'c'",
            (schema, "stake"),
        ).fetchall()
    names = [r[0] for r in rows]
    assert CHECK_NAME[:63] in names, names