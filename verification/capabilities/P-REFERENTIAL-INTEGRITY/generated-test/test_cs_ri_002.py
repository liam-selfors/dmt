# hotdocs-criterion: sha256:3036bb25f9eaaa4d393c4eba81f8c051810a94cf220c6699128d6a60a4f909d7
"""CS-RI-002: on a postgres target, a foreign key declared in the project is
enforced natively, so inserting an orders row whose customer_id has no
customer row is rejected by postgres with a foreign key violation."""

import io
import json
import os
import uuid
from contextlib import redirect_stderr, redirect_stdout

import pytest

import conformance_task  # noqa: F401
import connectors  # noqa: F401
import constraint_fixtures  # noqa: F401
import deploy_task
import dialect_bigquery  # noqa: F401
import dialect_core  # noqa: F401
import dialect_databricks  # noqa: F401
import dialect_duckdb  # noqa: F401
import dialect_oracle  # noqa: F401
import dialect_postgres  # noqa: F401
import dialect_redshift  # noqa: F401
import dialect_snowflake  # noqa: F401
import dialect_tsql  # noqa: F401
import integrity_tests  # noqa: F401
import migration_planner  # noqa: F401


DSN_VAR = "DMT_TEST_POSTGRES_DSN"


def _write(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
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
    _write(
        os.path.join(project_dir, "models", "shop.yml"),
        "version: 1\n"
        + "entities:\n"
        + "  - name: customer\n"
        + "    columns:\n"
        + "      - {name: id, type: bigint, primary_key: true}\n"
        + "  - name: orders\n"
        + "    columns:\n"
        + "      - {name: id, type: bigint, primary_key: true}\n"
        + "      - {name: customer_id, type: bigint, references: \"ref('customer')\"}\n"
        + "      - {name: amount, type: \"decimal(12,2)\"}\n",
    )


def _run(verb, args, project_dir):
    out = io.StringIO()
    err = io.StringIO()
    argv = [verb] + list(args) + ["--project-dir", project_dir, "--profiles-dir", project_dir]
    with redirect_stdout(out), redirect_stderr(err):
        code = deploy_task.main(argv)
    return code, out.getvalue() + err.getvalue()


def _qi(name):
    return '"' + name.replace('"', '""') + '"'


def test_cs_ri_002_postgres_rejects_orphan_order(tmp_path):
    dsn = os.environ.get(DSN_VAR)
    if not dsn:
        pytest.skip(DSN_VAR + " is not set")
    psycopg = pytest.importorskip("psycopg")

    schema = "dmt_ri002_" + uuid.uuid4().hex[:12]
    project_dir = str(tmp_path / "project")
    os.makedirs(project_dir)
    _build_project(project_dir, dsn, schema)

    try:
        code, output = _run("apply", [], project_dir)
        assert code == 0, "dmt apply failed (" + repr(code) + "):\n" + output

        with psycopg.connect(dsn, autocommit=True) as conn:
            with conn.cursor() as cur:
                cur.execute(
                    "SELECT COUNT(*) FROM information_schema.tables "
                    "WHERE table_schema = %s AND table_name IN ('customer', 'orders')",
                    [schema],
                )
                assert cur.fetchone()[0] == 2, "apply did not create customer and orders"

            rel = _qi(schema) + "." + _qi("orders")
            with pytest.raises(psycopg.Error) as excinfo:
                with conn.cursor() as cur:
                    cur.execute(
                        "INSERT INTO " + rel + " (id, customer_id, amount) VALUES (%s, %s, %s)",
                        [1, 99, 5],
                    )

            exc = excinfo.value
            sqlstate = getattr(exc, "sqlstate", None)
            if sqlstate is None:
                diag = getattr(exc, "diag", None)
                sqlstate = getattr(diag, "sqlstate", None) if diag is not None else None
            assert sqlstate == "23503", (
                "expected a foreign key violation (SQLSTATE 23503), got "
                + repr(sqlstate) + ": " + str(exc)
            )
            assert "foreign key" in str(exc).lower(), str(exc)

            with conn.cursor() as cur:
                cur.execute("SELECT COUNT(*) FROM " + rel)
                assert cur.fetchone()[0] == 0, "the orphan row was stored"
    finally:
        try:
            with psycopg.connect(dsn, autocommit=True) as conn:
                with conn.cursor() as cur:
                    cur.execute("DROP SCHEMA IF EXISTS " + _qi(schema) + " CASCADE")
        except Exception:
            pass