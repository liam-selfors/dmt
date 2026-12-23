# hotdocs-criterion: sha256:ec2cd025f689a5c84879b88b97f2278c411d74e28b295a429193bdc42c020f12
"""CS-SAFE-009: names longer than PostgreSQL's 63-character limit converge.

Given a postgres target and a project with entity "stake" whose unnamed
index over two long column names and whose check named "ck_stake_" + 60
x's both exceed 63 characters, "dmt apply" exits 0 with "Converged" and
the following "dmt plan --detailed-exitcode" exits 0 (issue #38).
"""

import json
import os
import uuid

import pytest

import deploy_task


DSN_VAR = "DMT_TEST_POSTGRES_DSN"
CHECK_NAME = "ck_stake_" + "x" * 60


def _drop_schema(dsn, schema):
    try:
        import psycopg
    except ImportError:
        return
    try:
        with psycopg.connect(dsn, autocommit=True) as conn:
            conn.execute('DROP SCHEMA IF EXISTS "' + schema + '" CASCADE')
    except Exception:
        pass


@pytest.fixture
def pg_project(tmp_path):
    dsn = os.environ.get(DSN_VAR)
    if not dsn:
        pytest.skip(DSN_VAR + " is not set")
    schema = "dmt_cs_safe_009_" + uuid.uuid4().hex[:12]
    project_dir = tmp_path / "project"
    project_dir.mkdir()
    (project_dir / "models").mkdir()

    (project_dir / "dmt_project.yml").write_text(
        "name: shop\nconfig-version: 1\n", encoding="utf-8"
    )
    profiles = (
        "shop:\n"
        "  target: dev\n"
        "  outputs:\n"
        "    dev:\n"
        "      type: postgres\n"
        "      dsn: " + json.dumps(dsn) + "\n"
        "      schema: " + json.dumps(schema) + "\n"
    )
    (project_dir / "profiles.yml").write_text(profiles, encoding="utf-8")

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
        "      - name: " + json.dumps(CHECK_NAME) + "\n"
        "        expression: " + json.dumps("id > 0") + "\n"
    )
    (project_dir / "models" / "stake.yml").write_text(model, encoding="utf-8")

    try:
        yield str(project_dir)
    finally:
        _drop_schema(dsn, schema)


def _run(capfd, verb_args, project_dir):
    capfd.readouterr()
    argv = list(verb_args) + [
        "--project-dir", project_dir,
        "--profiles-dir", project_dir,
    ]
    code = deploy_task.main(argv)
    captured = capfd.readouterr()
    return code, captured.out + captured.err


def test_cs_safe_009_long_names_converge_on_postgres(pg_project, capfd):
    assert len(CHECK_NAME) > 63

    apply_code, apply_out = _run(capfd, ["apply"], pg_project)
    assert apply_code == 0, "apply exited " + repr(apply_code) + ":\n" + apply_out
    assert "Converged" in apply_out, apply_out

    plan_code, plan_out = _run(capfd, ["plan", "--detailed-exitcode"], pg_project)
    assert plan_code == 0, (
        "plan --detailed-exitcode exited " + repr(plan_code) + ":\n" + plan_out
    )