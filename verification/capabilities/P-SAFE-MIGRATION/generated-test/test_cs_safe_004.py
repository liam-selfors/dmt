# hotdocs-criterion: sha256:50140d39e4e8fb65be120f8ab03b0e12d82769e58fc1de9c5c2a44ceb7b5f787
"""CS-SAFE-004: plan --preflight reports existing rows that violate a changed
check, and apply --preflight refuses (exit 2) and applies nothing."""

import json
import os
import uuid

import pytest

import deploy_task


DSN_VAR = "DMT_TEST_POSTGRES_DSN"


def _write(path, text):
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(text)


def _model_text(check_expression):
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
        "      - expression: " + json.dumps(check_expression) + "\n"
    )


def _run(capfd, project_dir, verb, *args):
    capfd.readouterr()
    argv = [verb] + list(args) + [
        "--project-dir", project_dir,
        "--profiles-dir", project_dir,
    ]
    code = deploy_task.main(argv)
    captured = capfd.readouterr()
    return code, captured.out + captured.err


@pytest.fixture
def pg():
    dsn = os.environ.get(DSN_VAR)
    if not dsn:
        pytest.skip(DSN_VAR + " is not set")
    psycopg = pytest.importorskip("psycopg")
    schema = "dmt_cs_safe_004_" + uuid.uuid4().hex[:12]
    conn = psycopg.connect(dsn, autocommit=True)
    try:
        yield dsn, schema, conn, psycopg
    finally:
        try:
            conn.execute('DROP SCHEMA IF EXISTS "' + schema + '" CASCADE')
        finally:
            conn.close()


def test_cs_safe_004_preflight_reports_and_refuses(tmp_path, pg, capfd):
    dsn, schema, conn, psycopg = pg
    project_dir = str(tmp_path.resolve())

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
        "      dsn: " + json.dumps(dsn) + "\n"
        "      schema: " + json.dumps(schema) + "\n",
    )
    os.makedirs(os.path.join(project_dir, "models"))
    model_path = os.path.join(project_dir, "models", "time_entry.yml")
    _write(model_path, _model_text("hours > 0 and hours <= 24"))

    # Given: the time_entry project applied to a postgres target.
    code, output = _run(capfd, project_dir, "apply")
    assert code == 0, output

    # A row (1, 22) inserted into time_entry.
    conn.execute(
        'INSERT INTO "' + schema + '".time_entry (id, hours) VALUES (1, 22)'
    )

    # And the check then changed.
    _write(model_path, _model_text("hours > 0 and hours <= 20"))

    # When: dmt plan --preflight.
    plan_code, plan_output = _run(capfd, project_dir, "plan", "--preflight")
    assert plan_code == 1, plan_output
    assert "1 existing row violates" in plan_output, plan_output

    # Then: dmt apply --preflight.
    apply_code, apply_output = _run(capfd, project_dir, "apply", "--preflight")
    assert apply_code == 2, apply_output

    # It applied nothing: the new check (<= 20) is not in place, so (2, 23)
    # can still be inserted.
    try:
        conn.execute(
            'INSERT INTO "' + schema + '".time_entry (id, hours) VALUES (2, 23)'
        )
    except psycopg.Error as exc:
        pytest.fail(
            "inserting (2, 23) failed, so apply --preflight changed the "
            "check: " + str(exc)
        )

    rows = conn.execute(
        'SELECT id, hours FROM "' + schema + '".time_entry ORDER BY id'
    ).fetchall()
    assert [tuple(r) for r in rows] == [(1, 22), (2, 23)]