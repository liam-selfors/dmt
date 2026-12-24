# hotdocs-criterion: sha256:f916cef793e44f27f2ff7842fba59b22549f46e81ee89e80b0c244a0c0f64640
"""CS-RI-002: on a postgres target, a foreign key declared in the model is
enforced natively, so inserting an orders row whose customer_id has no
customer row is rejected by postgres with a foreign key violation."""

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
        + "        references: \"ref('customer')\"\n"
        + "      - name: amount\n"
        + "        type: \"decimal(12,2)\"\n",
    )


def _run(verb, project_dir, *args):
    argv = [verb] + list(args) + [
        "--project-dir", project_dir,
        "--profiles-dir", project_dir,
    ]
    return deploy_task.main(argv)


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
        rc = _run("apply", project_dir)
        out = capsys.readouterr()
        assert rc == 0, "dmt apply failed: " + out.out + out.err

        with psycopg.connect(dsn, autocommit=True) as conn:
            with conn.cursor() as cur:
                cur.execute(
                    "SELECT count(*) FROM information_schema.tables "
                    "WHERE table_schema = %s AND table_name = 'orders'",
                    [schema],
                )
                assert cur.fetchone()[0] == 1, "orders was not deployed"

            error = None
            try:
                with conn.cursor() as cur:
                    cur.execute(
                        'INSERT INTO "' + schema + '".orders (id, customer_id, amount) '
                        "VALUES (1, 99, 5)"
                    )
            except psycopg.Error as exc:
                error = exc

            assert error is not None, "postgres accepted an orders row with an unknown customer_id"
            sqlstate = getattr(error, "sqlstate", None)
            if sqlstate is None and getattr(error, "diag", None) is not None:
                sqlstate = error.diag.sqlstate
            assert sqlstate == "23503", (
                "expected a foreign key violation (23503), got "
                + repr(sqlstate) + ": " + str(error)
            )
            assert isinstance(error, psycopg.errors.ForeignKeyViolation)

            with conn.cursor() as cur:
                cur.execute('SELECT count(*) FROM "' + schema + '".orders')
                assert cur.fetchone()[0] == 0
    finally:
        try:
            with psycopg.connect(dsn, autocommit=True) as conn:
                with conn.cursor() as cur:
                    cur.execute('DROP SCHEMA IF EXISTS "' + schema + '" CASCADE')
        except Exception:
            pass