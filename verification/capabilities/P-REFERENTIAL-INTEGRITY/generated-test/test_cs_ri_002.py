# hotdocs-criterion: sha256:22d8ac9225448ff1aa173f4b5a8bbb23b8b52022eb71467e3cc555fc548b3a3c
import json
import os
import uuid

import pytest

import conformance_task
import connectors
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


MODEL_FILE = (
    "version: 1\n"
    "entities:\n"
    "  - name: customer\n"
    "    columns:\n"
    "      - name: id\n"
    "        type: bigint\n"
    "        primary_key: true\n"
    "      - name: email\n"
    "        type: string(320)\n"
    "  - name: orders\n"
    "    columns:\n"
    "      - name: id\n"
    "        type: bigint\n"
    "        primary_key: true\n"
    "      - name: customer_id\n"
    "        type: bigint\n"
    "        references: \"ref('customer')\"\n"
)


def _quote_ident(name):
    return '"' + name.replace('"', '""') + '"'


def _write_project(project_dir, dsn, schema):
    with open(os.path.join(project_dir, "dmt_project.yml"), "w") as fh:
        fh.write("name: shop\nconfig-version: 1\n")
    with open(os.path.join(project_dir, "profiles.yml"), "w") as fh:
        fh.write(
            "shop:\n"
            "  target: dev\n"
            "  outputs:\n"
            "    dev:\n"
            "      type: postgres\n"
            "      dsn: " + json.dumps(dsn) + "\n"
            "      schema: " + json.dumps(schema) + "\n"
        )
    models = os.path.join(project_dir, "models")
    os.makedirs(models, exist_ok=True)
    with open(os.path.join(models, "shop.yml"), "w") as fh:
        fh.write(MODEL_FILE)


def _drop_schema(psycopg, dsn, schema):
    try:
        with psycopg.connect(dsn, autocommit=True) as conn:
            conn.execute("DROP SCHEMA IF EXISTS " + _quote_ident(schema) + " CASCADE")
    except Exception:
        pass


def test_cs_ri_002_postgres_rejects_orphan_order_with_fk_violation(tmp_path, capsys):
    dsn = os.environ.get("DMT_TEST_POSTGRES_DSN")
    if not dsn:
        pytest.skip("DMT_TEST_POSTGRES_DSN is not set")
    psycopg = pytest.importorskip("psycopg")

    schema = "dmt_cs_ri_002_" + uuid.uuid4().hex[:12]
    project_dir = str(tmp_path)
    _write_project(project_dir, dsn, schema)

    try:
        code = deploy_task.main(
            ["apply", "--project-dir", project_dir, "--profiles-dir", project_dir]
        )
        captured = capsys.readouterr()
        assert code == 0, (
            "dmt apply failed with exit code " + repr(code)
            + "\nstdout:\n" + captured.out + "\nstderr:\n" + captured.err
        )

        orders = _quote_ident(schema) + "." + _quote_ident("orders")
        customer = _quote_ident(schema) + "." + _quote_ident("customer")

        with psycopg.connect(dsn, autocommit=True) as conn:
            # Sanity: both tables exist and the customer table is empty.
            rows = conn.execute("SELECT COUNT(*) FROM " + customer).fetchall()
            assert rows[0][0] == 0

            with pytest.raises(psycopg.Error) as excinfo:
                conn.execute(
                    "INSERT INTO " + orders + " (id, customer_id) VALUES (1, 999999)"
                )

            err = excinfo.value
            sqlstate = getattr(err, "sqlstate", None)
            if sqlstate is None and getattr(err, "diag", None) is not None:
                sqlstate = err.diag.sqlstate
            assert sqlstate == "23503", (
                "expected a foreign key violation (SQLSTATE 23503), got "
                + repr(sqlstate) + ": " + str(err)
            )
            fk_violation = getattr(getattr(psycopg, "errors", None), "ForeignKeyViolation", None)
            if fk_violation is not None:
                assert isinstance(err, fk_violation)

            # The rejected row was not stored.
            rows = conn.execute("SELECT COUNT(*) FROM " + orders).fetchall()
            assert rows[0][0] == 0
    finally:
        _drop_schema(psycopg, dsn, schema)