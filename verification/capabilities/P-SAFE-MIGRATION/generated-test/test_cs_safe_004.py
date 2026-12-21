# hotdocs-criterion: sha256:8475c450fb4054aab9226c5389240ca63db091baf550ed2a28d098e9a076880c
"""CS-SAFE-004: a preflight plan reports existing rows that violate a
tightened check, and a preflight apply refuses and applies nothing."""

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
        + "entities:\n"
        + "  - name: time_entry\n"
        + "    checks:\n"
        + "      - expression: " + json.dumps(check_expression) + "\n"
        + "    columns:\n"
        + "      - name: id\n"
        + "        type: bigint\n"
        + "        primary_key: true\n"
        + "      - name: hours\n"
        + "        type: integer\n"
    )


def _make_project(project_dir, dsn, schema):
    _write(
        os.path.join(project_dir, "dmt_project.yml"),
        "name: shop\nconfig-version: 1\n",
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
    os.makedirs(os.path.join(project_dir, "models"), exist_ok=True)
    _write(
        os.path.join(project_dir, "models", "time_entry.yml"),
        _model_text("hours > 0 and hours <= 24"),
    )


def _run(capfd, verb, project_dir, *args):
    capfd.readouterr()
    argv = [verb] + list(args) + [
        "--project-dir", str(project_dir),
        "--profiles-dir", str(project_dir),
    ]
    code = deploy_task.main(argv)
    out, err = capfd.readouterr()
    return code, out + err


def _execute(dsn, sql, params=None):
    psycopg = pytest.importorskip("psycopg")
    with psycopg.connect(dsn, autocommit=True) as conn:
        with conn.cursor() as cur:
            cur.execute(sql, params)


def test_cs_safe_004_preflight_refuses_tightened_check(tmp_path, capfd):
    dsn = os.environ.get(DSN_VAR)
    if not dsn:
        pytest.skip(DSN_VAR + " is not set")
    pytest.importorskip("psycopg")

    schema = "dmt_cs_safe_004_" + uuid.uuid4().hex[:12]
    project_dir = str(tmp_path)
    _make_project(project_dir, dsn, schema)
    table = '"' + schema + '"."time_entry"'

    try:
        code, out = _run(capfd, "apply", project_dir)
        assert code == 0, out

        _execute(dsn, "INSERT INTO " + table + " (id, hours) VALUES (%s, %s)", (1, 22))

        _write(
            os.path.join(project_dir, "models", "time_entry.yml"),
            _model_text("hours > 0 and hours <= 20"),
        )

        plan_code, plan_out = _run(capfd, "plan", project_dir, "--preflight")
        assert plan_code == 1, plan_out
        assert "1 existing rows violate" in plan_out, plan_out

        apply_code, apply_out = _run(capfd, "apply", project_dir, "--preflight")
        assert apply_code == 2, apply_out

        # Nothing was applied: the old check (hours <= 24) still governs,
        # so a row with 23 hours is still accepted.
        _execute(dsn, "INSERT INTO " + table + " (id, hours) VALUES (%s, %s)", (2, 23))
    finally:
        try:
            _execute(dsn, 'DROP SCHEMA IF EXISTS "' + schema + '" CASCADE')
        except Exception:
            pass