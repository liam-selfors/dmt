# hotdocs-criterion: sha256:13618bf649cc84b1a010006a50927da260d8b5d8d16e82914f9e6ca3d16e369f
"""CS-RI-002: on a postgres target, a foreign key declared in the project is
enforced natively, so an order with an unknown customer_id is rejected by
postgres with a foreign key violation."""

import json
import os
import uuid

import pytest

import deploy_task


MODEL = (
    "version: 1\n"
    "entities:\n"
    "  - name: customer\n"
    "    columns:\n"
    "      - name: id\n"
    "        type: bigint\n"
    "        primary_key: true\n"
    "      - name: name\n"
    "        type: string\n"
    "  - name: orders\n"
    "    columns:\n"
    "      - name: id\n"
    "        type: bigint\n"
    "        primary_key: true\n"
    "      - name: customer_id\n"
    "        type: bigint\n"
    "        references: \"ref('customer')\"\n"
    "      - name: amount\n"
    "        type: \"decimal(12,2)\"\n"
)


def _write_project(project_dir, dsn, schema):
    with open(os.path.join(project_dir, "dmt_project.yml"), "w") as fh:
        fh.write("name: shop\nconfig-version: 1\n")
    profiles = (
        "shop:\n"
        "  target: dev\n"
        "  outputs:\n"
        "    dev:\n"
        "      type: postgres\n"
        "      dsn: " + json.dumps(dsn) + "\n"
        "      schema: " + json.dumps(schema) + "\n"
    )
    with open(os.path.join(project_dir, "profiles.yml"), "w") as fh:
        fh.write(profiles)
    models_dir = os.path.join(project_dir, "models")
    os.makedirs(models_dir)
    with open(os.path.join(models_dir, "shop.yml"), "w") as fh:
        fh.write(MODEL)


def test_cs_ri_002_postgres_rejects_orphan_order(tmp_path, capsys):
    dsn = os.environ.get("DMT_TEST_POSTGRES_DSN")
    if not dsn:
        pytest.skip("DMT_TEST_POSTGRES_DSN is not set")
    psycopg = pytest.importorskip("psycopg")

    schema = "dmt_cs_ri_002_" + uuid.uuid4().hex[:12]
    project_dir = str(tmp_path)
    _write_project(project_dir, dsn, schema)

    conn = psycopg.connect(dsn, autocommit=True)
    try:
        try:
            code = deploy_task.main(
                ["apply", "--project-dir", project_dir, "--profiles-dir", project_dir]
            )
            out = capsys.readouterr()
            assert code == 0, "dmt apply failed: " + out.out + out.err

            # A valid customer and order are accepted.
            conn.execute(
                'INSERT INTO "' + schema + '".customer (id, name) VALUES (%s, %s)',
                [1, "alice"],
            )
            conn.execute(
                'INSERT INTO "' + schema + '".orders (id, customer_id, amount) VALUES (%s, %s, %s)',
                [1, 1, 5],
            )

            # An order whose customer does not exist is rejected by postgres.
            with pytest.raises(psycopg.Error) as excinfo:
                conn.execute(
                    'INSERT INTO "' + schema + '".orders (id, customer_id, amount) VALUES (%s, %s, %s)',
                    [2, 99, 5],
                )
            err = excinfo.value
            assert isinstance(err, psycopg.errors.ForeignKeyViolation), repr(err)
            assert err.sqlstate == "23503"

            rows = conn.execute(
                'SELECT id FROM "' + schema + '".orders WHERE customer_id = %s', [99]
            ).fetchall()
            assert rows == []
        finally:
            conn.execute('DROP SCHEMA IF EXISTS "' + schema + '" CASCADE')
    finally:
        conn.close()