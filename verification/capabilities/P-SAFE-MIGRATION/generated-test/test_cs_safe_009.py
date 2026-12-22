# hotdocs-criterion: sha256:90b90fc87d8f3fd436501e62c5d95db84e4dc9d49b0b894c991c219cf20ee7b6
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

import deploy_task


DSN_ENV = "DMT_TEST_POSTGRES_DSN"
CHECK_NAME = "ck_stake_" + "x" * 60


def _write(path, text):
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(text)


def _build_project(project_dir, dsn, schema):
    _write(
        os.path.join(project_dir, "dmt_project.yml"),
        "name: shop\n" + "config-version: 1\n",
    )
    _write(
        os.path.join(project_dir, "profiles.yml"),
        "shop:\n"
        + "  target: dev\n"
        + "  outputs:\n"
        + "    dev:\n"
        + "      type: postgres\n"
        + "      dsn: " + json.dumps(dsn) + "\n"
        + "      schema: " + json.dumps(schema) + "\n",
    )
    models_dir = os.path.join(project_dir, "models")
    os.makedirs(models_dir, exist_ok=True)
    _write(
        os.path.join(models_dir, "stake.yml"),
        "version: 1\n"
        + "entities:\n"
        + "  - name: stake\n"
        + "    columns:\n"
        + "      - name: id\n"
        + "        type: bigint\n"
        + "        primary_key: true\n"
        + "      - name: closed_by_side_of_the_user\n"
        + "        type: string(4)\n"
        + "      - name: closed_popularity_of_the_subject\n"
        + "        type: bigint\n"
        + "    indexes:\n"
        + "      - columns: [closed_by_side_of_the_user, closed_popularity_of_the_subject]\n"
        + "    checks:\n"
        + "      - name: " + json.dumps(CHECK_NAME) + "\n"
        + "        expression: " + json.dumps("id > 0") + "\n",
    )


def _run(capfd, project_dir, *args):
    capfd.readouterr()
    argv = list(args) + ["--project-dir", project_dir, "--profiles-dir", project_dir]
    code = deploy_task.main(argv)
    captured = capfd.readouterr()
    return code, captured.out + captured.err


def _drop_schema(dsn, schema):
    try:
        import psycopg
    except ImportError:
        return
    try:
        with psycopg.connect(dsn, autocommit=True) as conn:
            conn.execute('DROP SCHEMA IF EXISTS "' + schema.replace('"', '""') + '" CASCADE')
    except Exception:
        pass


def test_cs_safe_009_long_names_converge_on_postgres(tmp_path, capfd):
    dsn = os.environ.get(DSN_ENV)
    if not dsn:
        pytest.skip(DSN_ENV + " is not set")

    assert len(CHECK_NAME) == 69

    schema = "dmt_cs_safe_009_" + uuid.uuid4().hex[:12]
    project_dir = str(tmp_path / "project")
    os.makedirs(project_dir)
    _build_project(project_dir, dsn, schema)

    try:
        apply_code, apply_out = _run(capfd, project_dir, "apply")
        assert apply_code == 0, "apply exited " + repr(apply_code) + ":\n" + apply_out
        assert "Converged" in apply_out, "apply output lacks Converged:\n" + apply_out

        plan_code, plan_out = _run(capfd, project_dir, "plan", "--detailed-exitcode")
        assert plan_code == 0, "plan exited " + repr(plan_code) + ":\n" + plan_out
    finally:
        _drop_schema(dsn, schema)