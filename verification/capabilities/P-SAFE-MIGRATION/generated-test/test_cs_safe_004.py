# hotdocs-criterion: sha256:ece6f98ba196809a42259d4d70a752633e2d8ad09e84198c9db805c2bcf38290
import json
import os
import uuid

import pytest

import deploy_task


DSN_VAR = "DMT_TEST_POSTGRES_DSN"


def _write(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(text)


def _model(check_expression):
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


def _run(verb_args, project_dir, capfd):
    capfd.readouterr()
    argv = list(verb_args) + [
        "--project-dir",
        project_dir,
        "--profiles-dir",
        project_dir,
    ]
    code = deploy_task.main(argv)
    captured = capfd.readouterr()
    return code, captured.out + captured.err


def test_cs_safe_004_preflight_refuses_check_violated_by_existing_rows(tmp_path, capfd):
    dsn = os.environ.get(DSN_VAR)
    if not dsn:
        pytest.skip(DSN_VAR + " is not set")
    psycopg = pytest.importorskip("psycopg")

    schema = "dmt_cs_safe_004_" + uuid.uuid4().hex[:12]
    project_dir = str(tmp_path / "project")
    os.makedirs(project_dir, exist_ok=True)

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
    model_path = os.path.join(project_dir, "models", "time_entry.yml")
    _write(model_path, _model("hours > 0 and hours <= 24"))

    conn = psycopg.connect(dsn, autocommit=True)
    try:
        table = '"' + schema + '"."time_entry"'

        code, out = _run(["apply"], project_dir, capfd)
        assert code == 0, out

        conn.execute("INSERT INTO " + table + " (id, hours) VALUES (1, 22)")

        _write(model_path, _model("hours > 0 and hours <= 20"))

        plan_code, plan_out = _run(["plan", "--preflight"], project_dir, capfd)
        assert plan_code == 1, plan_out
        assert "1 existing row violates" in plan_out, plan_out

        apply_code, apply_out = _run(["apply", "--preflight"], project_dir, capfd)
        assert apply_code == 2, apply_out

        # Nothing was applied: the old check (hours <= 24) is still the one
        # in force, so a row with 23 hours is still accepted.
        conn.execute("INSERT INTO " + table + " (id, hours) VALUES (2, 23)")
        rows = conn.execute(
            "SELECT id, hours FROM " + table + " ORDER BY id"
        ).fetchall()
        assert [tuple(r) for r in rows] == [(1, 22), (2, 23)]
    finally:
        try:
            conn.execute('DROP SCHEMA IF EXISTS "' + schema + '" CASCADE')
        finally:
            conn.close()