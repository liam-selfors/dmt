# hotdocs-criterion: sha256:9db3cd915ab0a3671573a5f48a6977842cb5575d89ef7f8dbe17eb856f3de7a8
"""CS-SAFE-004: preflight refuses a check that existing rows violate.

Given that time_entry project applied to a postgres target, a row
  (1, 22) inserted into time_entry, and the check then changed to
  "hours > 0 and hours <= 20"
When "dmt plan --preflight" runs, then "dmt apply --preflight"
Then the plan exits 1 and its output contains "1 existing rows violate";
  the apply exits 2 and applies nothing, so inserting the row (2, 23)
  into time_entry still succeeds
"""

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


def _write(path, text):
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(text)


def _write_project(project_dir, dsn, schema):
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
        + "      dsn: " + repr(dsn) + "\n"
        + "      schema: " + repr(schema) + "\n",
    )
    os.makedirs(os.path.join(project_dir, "models"), exist_ok=True)


def _write_model(project_dir, check_expression):
    _write(
        os.path.join(project_dir, "models", "time_entry.yml"),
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
        + "      - expression: " + repr(check_expression) + "\n",
    )


def _run(capfd, project_dir, verb, *args):
    capfd.readouterr()
    argv = [verb] + list(args) + [
        "--project-dir", project_dir,
        "--profiles-dir", project_dir,
    ]
    try:
        code = deploy_task.main(argv)
    except SystemExit as exc:  # defensive: main should return, not exit
        code = exc.code
    out = capfd.readouterr()
    return code, out.out + out.err


def _quote(ident):
    return '"' + ident.replace('"', '""') + '"'


def test_cs_safe_004_preflight_refuses_violating_check(tmp_path, capfd):
    dsn = os.environ.get(DSN_VAR)
    if not dsn:
        pytest.skip(DSN_VAR + " is not set")
    psycopg = pytest.importorskip("psycopg")

    schema = "dmt_cs_safe_004_" + uuid.uuid4().hex[:12]
    project_dir = str(tmp_path / "project")
    os.makedirs(project_dir)
    _write_project(project_dir, dsn, schema)
    _write_model(project_dir, "hours > 0 and hours <= 24")

    table = _quote(schema) + ".time_entry"
    try:
        code, output = _run(capfd, project_dir, "apply")
        assert code == 0, "initial apply failed:\n" + output

        with psycopg.connect(dsn, autocommit=True) as conn:
            conn.execute("INSERT INTO " + table + " (id, hours) VALUES (1, 22)")

        _write_model(project_dir, "hours > 0 and hours <= 20")

        plan_code, plan_output = _run(capfd, project_dir, "plan", "--preflight")
        assert plan_code == 1, (
            "plan --preflight exit " + repr(plan_code) + ":\n" + plan_output
        )
        assert "1 existing rows violate" in plan_output, plan_output

        apply_code, apply_output = _run(capfd, project_dir, "apply", "--preflight")
        assert apply_code == 2, (
            "apply --preflight exit " + repr(apply_code) + ":\n" + apply_output
        )

        # Nothing was applied: the old check (hours <= 24) still governs.
        with psycopg.connect(dsn, autocommit=True) as conn:
            conn.execute("INSERT INTO " + table + " (id, hours) VALUES (2, 23)")
            rows = conn.execute(
                "SELECT id, hours FROM " + table + " ORDER BY id"
            ).fetchall()
        assert [tuple(r) for r in rows] == [(1, 22), (2, 23)]
    finally:
        try:
            with psycopg.connect(dsn, autocommit=True) as conn:
                conn.execute("DROP SCHEMA IF EXISTS " + _quote(schema) + " CASCADE")
        except Exception:
            pass