# hotdocs-criterion: sha256:d69cb4e599c39edac9c4524745bf26ebb52ab5052debf82b2ee4818ba7525f46
"""CS-SAFE-004: preflight refuses a check that existing rows violate.

Given the time_entry project applied to a postgres target, a row (1, 22)
inserted into time_entry, and the check then changed to
"hours > 0 and hours <= 20":
When "dmt plan --preflight" runs, then "dmt apply --preflight",
Then the plan exits 1 and its output contains "1 existing rows violate";
the apply exits 2 and applies nothing, so inserting the row (2, 23) into
time_entry still succeeds.
"""

import json
import os
import uuid
from pathlib import Path

import pytest

import deploy_task


DSN_ENV = "DMT_TEST_POSTGRES_DSN"


def _yaml_str(value):
    # A JSON string is a valid YAML double-quoted scalar.
    return json.dumps(str(value))


def _write_project(project_dir, dsn, schema, check_expression):
    project_dir = Path(project_dir)
    (project_dir / "dmt_project.yml").write_text(
        "name: shop\n" + "config-version: 1\n", encoding="utf-8"
    )
    (project_dir / "profiles.yml").write_text(
        "shop:\n"
        + "  target: dev\n"
        + "  outputs:\n"
        + "    dev:\n"
        + "      type: postgres\n"
        + "      dsn: " + _yaml_str(dsn) + "\n"
        + "      schema: " + _yaml_str(schema) + "\n",
        encoding="utf-8",
    )
    _write_model(project_dir, check_expression)


def _write_model(project_dir, check_expression):
    models = Path(project_dir) / "models"
    models.mkdir(exist_ok=True)
    (models / "time_entry.yml").write_text(
        "version: 1\n"
        + "entities:\n"
        + "  - name: time_entry\n"
        + "    checks:\n"
        + "      - expression: " + _yaml_str(check_expression) + "\n"
        + "    columns:\n"
        + "      - name: id\n"
        + "        type: bigint\n"
        + "        primary_key: true\n"
        + "      - name: hours\n"
        + "        type: integer\n",
        encoding="utf-8",
    )


def _run(capfd, verb, project_dir, *args):
    capfd.readouterr()
    argv = [verb] + list(args) + [
        "--project-dir", str(project_dir),
        "--profiles-dir", str(project_dir),
    ]
    code = deploy_task.main(argv)
    captured = capfd.readouterr()
    return code, (captured.out or "") + (captured.err or "")


def test_cs_safe_004_preflight_refuses_violating_check(tmp_path, capfd):
    dsn = os.environ.get(DSN_ENV)
    if not dsn:
        pytest.skip(DSN_ENV + " is not set")
    psycopg = pytest.importorskip("psycopg")

    schema = "dmt_cs_safe_004_" + uuid.uuid4().hex[:12]
    project_dir = tmp_path / "project"
    project_dir.mkdir()
    _write_project(project_dir, dsn, schema, "hours > 0 and hours <= 24")

    try:
        # Given: the project applied to postgres.
        code, out = _run(capfd, "apply", project_dir)
        assert code == 0, "initial apply failed:\n" + out

        # A row (1, 22) inserted into time_entry.
        with psycopg.connect(dsn, autocommit=True) as conn:
            conn.execute(
                'INSERT INTO "' + schema + '".time_entry (id, hours) VALUES (1, 22)'
            )

        # The check then changed to "hours > 0 and hours <= 20".
        _write_model(project_dir, "hours > 0 and hours <= 20")

        # When: dmt plan --preflight
        plan_code, plan_out = _run(capfd, "plan", project_dir, "--preflight")
        # Then: the plan exits 1 and reports the violating row.
        assert plan_code == 1, (
            "plan --preflight exit code " + repr(plan_code) + ":\n" + plan_out
        )
        assert "1 existing rows violate" in plan_out, plan_out

        # When: dmt apply --preflight
        apply_code, apply_out = _run(capfd, "apply", project_dir, "--preflight")
        # Then: the apply exits 2 (refused) ...
        assert apply_code == 2, (
            "apply --preflight exit code " + repr(apply_code) + ":\n" + apply_out
        )

        # ... and applies nothing: the old check (<= 24) is still in force,
        # so inserting (2, 23) still succeeds.
        with psycopg.connect(dsn, autocommit=True) as conn:
            conn.execute(
                'INSERT INTO "' + schema + '".time_entry (id, hours) VALUES (2, 23)'
            )
            rows = conn.execute(
                'SELECT id, hours FROM "' + schema + '".time_entry ORDER BY id'
            ).fetchall()
        assert [tuple(r) for r in rows] == [(1, 22), (2, 23)]
    finally:
        try:
            with psycopg.connect(dsn, autocommit=True) as conn:
                conn.execute('DROP SCHEMA IF EXISTS "' + schema + '" CASCADE')
        except Exception:
            pass