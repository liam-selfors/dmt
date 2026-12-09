# hotdocs-criterion: sha256:b88255a947cfeff5f09ad5bba31250771d73311802647831c6858401e64567d1
"""CS-SAFE-004: a preflight finds existing rows that violate a tightened
check; plan exits 1 reporting them, apply exits 2 and applies nothing."""

import json
import os
import uuid

import pytest

import catalog_introspector
import conformance_task
import connectors
import dependency_graph
import deploy_executor
import deploy_task
import dialect_bigquery
import dialect_databricks
import dialect_duckdb
import dialect_oracle
import dialect_postgres
import dialect_redshift
import dialect_snowflake
import dialect_tsql
import diff_engine
import migration_planner
import type_system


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


def _make_project(project_dir, dsn, schema):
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
    os.makedirs(os.path.join(project_dir, "models"), exist_ok=True)
    _write(
        os.path.join(project_dir, "models", "time_entry.yml"),
        _model_text("hours > 0 and hours <= 24"),
    )


def _run(verb_args, project_dir):
    argv = list(verb_args) + [
        "--project-dir", project_dir,
        "--profiles-dir", project_dir,
    ]
    return deploy_task.main(argv)


def _output(capfd):
    captured = capfd.readouterr()
    return (captured.out or "") + (captured.err or "")


def test_cs_safe_004_preflight_reports_violations_and_apply_applies_nothing(
    tmp_path, capfd
):
    dsn = os.environ.get(DSN_VAR)
    if not dsn:
        pytest.skip(DSN_VAR + " is not set")
    psycopg = pytest.importorskip("psycopg")

    project_dir = str(tmp_path.resolve())
    schema = "dmt_cs_safe_004_" + uuid.uuid4().hex[:12]
    _make_project(project_dir, dsn, schema)

    def sql(statement):
        with psycopg.connect(dsn, autocommit=True) as conn:
            conn.execute(statement)

    table = '"' + schema + '"."time_entry"'

    try:
        # Given: the time_entry project applied to a postgres target.
        _output(capfd)
        rc = _run(["apply"], project_dir)
        out = _output(capfd)
        assert rc == 0, "initial apply failed (exit %r):\n%s" % (rc, out)

        # A row (1, 22) is inserted, valid under the current check (<= 24).
        sql("INSERT INTO " + table + " (id, hours) VALUES (1, 22)")

        # The check is then tightened to "hours > 0 and hours <= 20".
        _write(
            os.path.join(project_dir, "models", "time_entry.yml"),
            _model_text("hours > 0 and hours <= 20"),
        )

        # When: dmt plan --preflight runs.
        _output(capfd)
        plan_rc = _run(["plan", "--preflight"], project_dir)
        plan_out = _output(capfd)

        # Then: the plan exits 1 and reports the violating existing row.
        assert plan_rc == 1, (
            "plan --preflight exit %r, expected 1:\n%s" % (plan_rc, plan_out)
        )
        assert "1 existing rows violate" in plan_out, plan_out

        # When: dmt apply --preflight runs.
        _output(capfd)
        apply_rc = _run(["apply", "--preflight"], project_dir)
        apply_out = _output(capfd)

        # Then: the apply exits 2.
        assert apply_rc == 2, (
            "apply --preflight exit %r, expected 2:\n%s" % (apply_rc, apply_out)
        )

        # And it applied nothing: the new check (<= 20) is not in force,
        # so inserting (2, 23) still succeeds.
        try:
            sql("INSERT INTO " + table + " (id, hours) VALUES (2, 23)")
        except Exception as exc:  # pragma: no cover - failure path
            pytest.fail(
                "inserting (2, 23) failed, so apply --preflight changed the "
                "table: " + repr(exc)
            )
    finally:
        try:
            sql('DROP SCHEMA IF EXISTS "' + schema + '" CASCADE')
        except Exception:
            pass