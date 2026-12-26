# hotdocs-criterion: sha256:563229c76f2fee9cb79b8016ce1a61b2b368656a48b9b1ad21863207a311b2e7
"""CS-SAFE-009: names longer than PostgreSQL's 63-character limit converge.

Given a postgres target and a project with entity "stake" (columns id
bigint primary key, closed_by_side_of_the_user string(4) and
closed_popularity_of_the_subject bigint), an index without a name on
[closed_by_side_of_the_user, closed_popularity_of_the_subject], and a
check named "ck_stake_" followed by 60 letters x, "id > 0"
When "dmt apply" runs, then "dmt plan --detailed-exitcode"
Then the apply exits 0 and its output contains "Converged", and the plan
exits 0, though PostgreSQL keeps only the first 63 characters of both
names (issue #38)
"""

import json
import os
import uuid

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


DSN_VAR = "DMT_TEST_POSTGRES_DSN"
CHECK_NAME = "ck_stake_" + "x" * 60


def _yaml_str(value):
    # A JSON string is a valid double-quoted YAML scalar.
    return json.dumps(value)


def _write_project(project_dir, dsn, schema):
    with open(os.path.join(project_dir, "dmt_project.yml"), "w") as fh:
        fh.write("name: shop\n")
        fh.write("config-version: 1\n")

    profiles = (
        "shop:\n"
        "  target: dev\n"
        "  outputs:\n"
        "    dev:\n"
        "      type: postgres\n"
        "      dsn: " + _yaml_str(dsn) + "\n"
        "      schema: " + _yaml_str(schema) + "\n"
    )
    with open(os.path.join(project_dir, "profiles.yml"), "w") as fh:
        fh.write(profiles)

    models_dir = os.path.join(project_dir, "models")
    os.makedirs(models_dir)
    model = (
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
        "      - name: " + _yaml_str(CHECK_NAME) + "\n"
        "        expression: " + _yaml_str("id > 0") + "\n"
    )
    with open(os.path.join(models_dir, "stake.yml"), "w") as fh:
        fh.write(model)


def _drop_schema(dsn, schema):
    psycopg = pytest.importorskip("psycopg")
    with psycopg.connect(dsn, autocommit=True) as conn:
        conn.execute('DROP SCHEMA IF EXISTS "' + schema.replace('"', '""') + '" CASCADE')


def _run(verb_args, project_dir, capfd):
    capfd.readouterr()
    argv = list(verb_args) + ["--project-dir", project_dir, "--profiles-dir", project_dir]
    code = deploy_task.main(argv)
    captured = capfd.readouterr()
    return code, captured.out + captured.err


def test_cs_safe_009_long_names_converge_on_postgres(tmp_path, capfd):
    dsn = os.environ.get(DSN_VAR)
    if not dsn:
        pytest.skip(DSN_VAR + " is not set")

    assert len(CHECK_NAME) == 69

    schema = "dmt_cs_safe_009_" + uuid.uuid4().hex[:10]
    project_dir = str(tmp_path / "project")
    os.makedirs(project_dir)
    _write_project(project_dir, dsn, schema)

    try:
        apply_code, apply_out = _run(["apply"], project_dir, capfd)
        assert apply_code == 0, apply_out
        assert "Converged" in apply_out, apply_out

        plan_code, plan_out = _run(["plan", "--detailed-exitcode"], project_dir, capfd)
        assert plan_code == 0, plan_out
    finally:
        _drop_schema(dsn, schema)