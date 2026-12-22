# hotdocs-criterion: sha256:7013041042f30cd0e24b225326f04033d5a7ec76a88204a1a90b2754abaf9d9b
"""CS-SAFE-009: names longer than PostgreSQL's 63-character limit converge.

Given a postgres target and a project with entity "stake" whose unnamed
index over two long column names and whose check named "ck_stake_" + 60
x's both exceed 63 characters, "dmt apply" exits 0 with "Converged" and
the following "dmt plan --detailed-exitcode" exits 0 (issue #38).
"""

import os
import uuid

import pytest

import deploy_task


DSN_VAR = "DMT_TEST_POSTGRES_DSN"


def _write(path, text):
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(text)


def _project(tmp_path, dsn, schema):
    project_dir = str(tmp_path)
    _write(
        os.path.join(project_dir, "dmt_project.yml"),
        "name: shop\nconfig-version: 1\n",
    )
    _write(
        os.path.join(project_dir, "profiles.yml"),
        "shop:\n"
        "  target: dev\n"
        "  outputs:\n"
        "    dev:\n"
        "      type: postgres\n"
        "      dsn: " + repr(dsn) + "\n"
        "      schema: " + repr(schema) + "\n",
    )
    os.makedirs(os.path.join(project_dir, "models"), exist_ok=True)
    check_name = "ck_stake_" + ("x" * 60)
    _write(
        os.path.join(project_dir, "models", "stake.yml"),
        "version: 1\n"
        "entities:\n"
        "  - name: stake\n"
        "    columns:\n"
        "      - name: id\n"
        "        type: bigint\n"
        "        primary_key: true\n"
        "      - name: closed_by_side_of_the_user\n"
        "        type: " + repr("string(4)") + "\n"
        "      - name: closed_popularity_of_the_subject\n"
        "        type: bigint\n"
        "    indexes:\n"
        "      - columns: [closed_by_side_of_the_user, closed_popularity_of_the_subject]\n"
        "    checks:\n"
        "      - name: " + repr(check_name) + "\n"
        "        expression: " + repr("id > 0") + "\n",
    )
    return project_dir


def _run(capfd, verb_args, project_dir):
    capfd.readouterr()
    code = deploy_task.main(
        list(verb_args) + ["--project-dir", project_dir, "--profiles-dir", project_dir]
    )
    out, err = capfd.readouterr()
    return code, out + err


def test_cs_safe_009_long_names_converge_on_postgres(tmp_path, capfd):
    dsn = os.environ.get(DSN_VAR)
    if not dsn:
        pytest.skip(DSN_VAR + " is not set")
    psycopg = pytest.importorskip("psycopg")

    schema = "dmt_cs_safe_009_" + uuid.uuid4().hex[:10]
    project_dir = _project(tmp_path, dsn, schema)

    try:
        apply_code, apply_out = _run(capfd, ["apply"], project_dir)
        assert apply_code == 0, apply_out
        assert "Converged" in apply_out, apply_out

        plan_code, plan_out = _run(capfd, ["plan", "--detailed-exitcode"], project_dir)
        assert plan_code == 0, plan_out
    finally:
        with psycopg.connect(dsn, autocommit=True) as conn:
            conn.execute('DROP SCHEMA IF EXISTS "' + schema + '" CASCADE')