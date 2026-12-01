# hotdocs-criterion: sha256:cd827cee3bafbc8333372650a4aab90938517a98811531ac559131796aab166b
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


DSN_VAR = "DMT_TEST_POSTGRES_DSN"


def write_project(project_dir, dsn, schema):
    with open(os.path.join(project_dir, "dmt_project.yml"), "w") as f:
        f.write("name: shop\n")
        f.write("config-version: 1\n")
    with open(os.path.join(project_dir, "profiles.yml"), "w") as f:
        f.write("shop:\n")
        f.write("  target: dev\n")
        f.write("  outputs:\n")
        f.write("    dev:\n")
        f.write("      type: postgres\n")
        f.write("      dsn: " + json.dumps(dsn) + "\n")
        f.write("      schema: " + json.dumps(schema) + "\n")
    models = os.path.join(project_dir, "models")
    os.makedirs(models, exist_ok=True)
    with open(os.path.join(models, "shop.yml"), "w") as f:
        f.write("version: 1\n")
        f.write("entities:\n")
        f.write("  - name: customer\n")
        f.write("    columns:\n")
        f.write("      - name: id\n")
        f.write("        type: bigint\n")
        f.write("        primary_key: true\n")
        f.write("      - name: email\n")
        f.write("        type: string(320)\n")
        f.write("  - name: orders\n")
        f.write("    columns:\n")
        f.write("      - name: id\n")
        f.write("        type: bigint\n")
        f.write("        primary_key: true\n")
        f.write("      - name: customer_id\n")
        f.write("        type: bigint\n")
        f.write("        references: \"ref('customer')\"\n")
        f.write("      - name: amount\n")
        f.write("        type: \"decimal(12,2)\"\n")


def run_dmt(module, verb, project_dir, *args):
    argv = [verb] + list(args) + ["--project-dir", project_dir, "--profiles-dir", project_dir]
    return module.main(argv)


def test_cs_ri_002_postgres_rejects_orphan_order(tmp_path, capsys):
    dsn = os.environ.get(DSN_VAR)
    if not dsn:
        pytest.skip(DSN_VAR + " is not set")
    psycopg = pytest.importorskip("psycopg")

    project_dir = str(tmp_path.resolve())
    schema = "dmt_ri_" + uuid.uuid4().hex[:12]
    write_project(project_dir, dsn, schema)

    try:
        code = run_dmt(deploy_task, "apply", project_dir)
        out = capsys.readouterr()
        assert code == 0, "dmt apply failed: " + out.out + out.err

        with psycopg.connect(dsn, autocommit=True) as conn:
            cur = conn.cursor()
            qs = '"' + schema + '"'
            # A valid customer and order are accepted.
            cur.execute("INSERT INTO " + qs + ".customer (id, email) VALUES (1, 'a@example.com')")
            cur.execute("INSERT INTO " + qs + ".orders (id, customer_id, amount) VALUES (1, 1, 10.00)")

            # An order for an unknown customer is rejected by postgres.
            with pytest.raises(psycopg.Error) as excinfo:
                cur.execute(
                    "INSERT INTO " + qs + ".orders (id, customer_id, amount) VALUES (2, 999999, 5.00)"
                )
            err = excinfo.value
            sqlstate = getattr(err, "sqlstate", None)
            if sqlstate is None and getattr(err, "diag", None) is not None:
                sqlstate = err.diag.sqlstate
            assert sqlstate == "23503", "expected foreign key violation, got " + repr(sqlstate) + ": " + str(err)
            assert isinstance(err, psycopg.errors.ForeignKeyViolation)

            cur.execute("SELECT COUNT(*) FROM " + qs + ".orders WHERE id = 2")
            assert cur.fetchone()[0] == 0
    finally:
        try:
            with psycopg.connect(dsn, autocommit=True) as conn:
                conn.execute('DROP SCHEMA IF EXISTS "' + schema + '" CASCADE')
        except Exception:
            pass