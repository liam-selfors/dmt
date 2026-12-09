# hotdocs-criterion: sha256:b69296acf68c6fd4f94a52db882b43f5e118dc0c965313b02006e659ac8df6bd
"""CS-RI-002: on a postgres target, an orders row whose customer_id has no
customer row is rejected by postgres with a foreign key violation."""

import json
import os
import uuid

import pytest

import conformance_task
import connectors
import constraint_fixtures
import deploy_task
import dialect_bigquery
import dialect_core
import dialect_databricks
import dialect_duckdb
import dialect_oracle
import dialect_postgres
import dialect_redshift
import dialect_snowflake
import dialect_tsql
import integrity_tests
import migration_planner


DSN_VAR = "DMT_TEST_POSTGRES_DSN"


def _yaml_str(value):
    # A JSON string is a valid YAML double-quoted scalar.
    return json.dumps(value)


def _write(path, text):
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(text)


def _build_project(project_dir, dsn, schema):
    os.makedirs(os.path.join(project_dir, "models"), exist_ok=True)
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
        + "      dsn: " + _yaml_str(dsn) + "\n"
        + "      schema: " + _yaml_str(schema) + "\n",
    )
    _write(
        os.path.join(project_dir, "models", "shop.yml"),
        "version: 1\n"
        + "entities:\n"
        + "  - name: customer\n"
        + "    columns:\n"
        + "      - name: id\n"
        + "        type: bigint\n"
        + "        primary_key: true\n"
        + "  - name: orders\n"
        + "    columns:\n"
        + "      - name: id\n"
        + "        type: bigint\n"
        + "        primary_key: true\n"
        + "      - name: customer_id\n"
        + "        type: bigint\n"
        + "        references: \"ref('customer')\"\n",
    )


def _drop_schema(psycopg, dsn, schema):
    try:
        with psycopg.connect(dsn, autocommit=True) as conn:
            conn.execute('DROP SCHEMA IF EXISTS "' + schema + '" CASCADE')
    except Exception:
        pass


def test_cs_ri_002_postgres_rejects_orphan_order(tmp_path, capsys):
    dsn = os.environ.get(DSN_VAR)
    if not dsn:
        pytest.skip(DSN_VAR + " is not set")
    psycopg = pytest.importorskip("psycopg")

    schema = "dmt_cs_ri_002_" + uuid.uuid4().hex[:12]
    project_dir = str(tmp_path / "project")
    os.makedirs(project_dir)
    _build_project(project_dir, dsn, schema)

    try:
        code = deploy_task.main(
            ["apply", "--project-dir", project_dir, "--profiles-dir", project_dir]
        )
        out = capsys.readouterr()
        assert code == 0, (
            "dmt apply failed with exit code " + repr(code)
            + "\nstdout:\n" + out.out + "\nstderr:\n" + out.err
        )

        with psycopg.connect(dsn, autocommit=True) as conn:
            with pytest.raises(psycopg.Error) as excinfo:
                conn.execute(
                    'INSERT INTO "' + schema + '".orders (id, customer_id) '
                    + "VALUES (1, 999999)"
                )
            err = excinfo.value
            sqlstate = getattr(err, "sqlstate", None)
            if sqlstate is None:
                diag = getattr(err, "diag", None)
                sqlstate = getattr(diag, "sqlstate", None) if diag else None
            assert sqlstate == "23503" or isinstance(
                err, psycopg.errors.ForeignKeyViolation
            ), "expected a foreign key violation, got " + repr(err)

            rows = conn.execute(
                'SELECT COUNT(*) FROM "' + schema + '".orders'
            ).fetchone()
            assert rows[0] == 0
    finally:
        _drop_schema(psycopg, dsn, schema)