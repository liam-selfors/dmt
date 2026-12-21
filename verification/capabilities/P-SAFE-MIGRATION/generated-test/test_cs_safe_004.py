# hotdocs-criterion: sha256:7c4ed6805c92900382276c8e6415e347bdbd7e81689ec3da900f5a849150d39c
"""CS-SAFE-004: preflight refuses a check change that existing rows violate.

Given that time_entry project applied to a postgres target, a row
(1, 22) inserted into time_entry, and the check then changed to
"hours > 0 and hours <= 20"
When "dmt plan --preflight" runs, then "dmt apply --preflight"
Then the plan exits 1 and its output contains "1 existing rows violate";
the apply exits 2 and applies nothing, so inserting the row (2, 23)
into time_entry still succeeds
"""

import json
import os
import uuid

import pytest

import deploy_task


DSN_ENV = "DMT_TEST_POSTGRES_DSN"


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _quote_ident(name):
    return '"' + name.replace('"', '""') + '"'


def _write(path, text):
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(text)


def _model_text(upper_bound):
    expression = "hours > 0 and hours <= " + str(upper_bound)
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
        + "      - expression: " + json.dumps(expression) + "\n"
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
    _write(os.path.join(project_dir, "models", "time_entry.yml"), _model_text(24))


def _run(capfd, project_dir, *args):
    capfd.readouterr()
    argv = list(args) + ["--project-dir", project_dir, "--profiles-dir", project_dir]
    code = deploy_task.main(argv)
    captured = capfd.readouterr()
    return code, captured.out + captured.err


def test_cs_safe_004_preflight_refuses_violated_check(tmp_path, capfd):
    dsn = os.environ.get(DSN_ENV)
    if not dsn:
        pytest.skip(DSN_ENV + " is not set")
    psycopg = pytest.importorskip("psycopg")

    project_dir = str(tmp_path / "project")
    os.makedirs(project_dir)
    schema = "dmt_cs_safe_004_" + uuid.uuid4().hex[:12]
    _make_project(project_dir, dsn, schema)

    table = _quote_ident(schema) + "." + _quote_ident("time_entry")

    try:
        # Given: the project applied to the postgres target.
        code, output = _run(capfd, project_dir, "apply")
        assert code == 0, "initial apply failed:\n" + output

        # A row (1, 22) inserted into time_entry.
        with psycopg.connect(dsn, autocommit=True) as conn:
            conn.execute(
                "INSERT INTO " + table + " (id, hours) VALUES (1, 22)"
            )

        # The check then changed to "hours > 0 and hours <= 20".
        _write(
            os.path.join(project_dir, "models", "time_entry.yml"),
            _model_text(20),
        )

        # When: dmt plan --preflight
        plan_code, plan_output = _run(capfd, project_dir, "plan", "--preflight")
        assert plan_code == 1, (
            "plan --preflight exit code " + repr(plan_code) + ":\n" + plan_output
        )
        assert "1 existing rows violate" in plan_output, plan_output

        # Then: dmt apply --preflight
        apply_code, apply_output = _run(capfd, project_dir, "apply", "--preflight")
        assert apply_code == 2, (
            "apply --preflight exit code " + repr(apply_code) + ":\n" + apply_output
        )

        # The apply applied nothing: the old check (<= 24) is still the
        # one in force, so a row with hours 23 is accepted.
        with psycopg.connect(dsn, autocommit=True) as conn:
            conn.execute(
                "INSERT INTO " + table + " (id, hours) VALUES (2, 23)"
            )
            rows = conn.execute(
                "SELECT id, hours FROM " + table + " ORDER BY id"
            ).fetchall()
        assert [tuple(r) for r in rows] == [(1, 22), (2, 23)]
    finally:
        try:
            with psycopg.connect(dsn, autocommit=True) as conn:
                conn.execute(
                    "DROP SCHEMA IF EXISTS " + _quote_ident(schema) + " CASCADE"
                )
        except Exception:
            pass