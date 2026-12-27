# hotdocs-criterion: sha256:eaf4e9112251e56ea5b53079d9b6bf41798bc6c57855825b9d677519658792b1
"""CS-RI-002: on a postgres target, a declared foreign key is enforced natively.

Given the same project (orders references customer) applied to a postgres
target, when a row with an unknown customer_id is inserted into orders,
then postgres rejects the insert with a foreign key violation.
"""

import contextlib
import io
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
        + "        references: \"ref('customer')\"\n",
    )


def _run(verb, project_dir, *args):
    argv = [verb] + list(args) + [
        "--project-dir", project_dir,
        "--profiles-dir", project_dir,
    ]
    out = io.StringIO()
    err = io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        code = deploy_task.main(argv)
    return code, out.getvalue() + err.getvalue()


def _drop_schema(psycopg, dsn, schema):
    try:
        with psycopg.connect(dsn, autocommit=True) as conn:
            conn.execute('DROP SCHEMA IF EXISTS "' + schema + '" CASCADE')
    except Exception:
        pass


def test_cs_ri_002_postgres_rejects_orphan_order(tmp_path):
    dsn = os.environ.get(DSN_VAR)
    if not dsn:
        pytest.skip(DSN_VAR + " is not set")
    psycopg = pytest.importorskip("psycopg")

    schema = "dmt_cs_ri_002_" + uuid.uuid4().hex[:12]
    project_dir = str(tmp_path / "project")
    os.makedirs(project_dir)
    _build_project(project_dir, dsn, schema)

    try:
        code, output = _run("apply", project_dir)
        assert code == 0, "dmt apply failed (exit " + str(code) + "):\n" + output

        with psycopg.connect(dsn, autocommit=True) as conn:
            # The tables exist and a valid row is accepted.
            conn.execute(
                'INSERT INTO "' + schema + '".customer (id) VALUES (1)'
            )
            conn.execute(
                'INSERT INTO "' + schema + '".orders (id, customer_id) VALUES (1, 1)'
            )

            with pytest.raises(psycopg.Error) as excinfo:
                conn.execute(
                    'INSERT INTO "' + schema + '".orders (id, customer_id) '
                    "VALUES (2, 999999)"
                )

            exc = excinfo.value
            sqlstate = getattr(exc, "sqlstate", None)
            assert isinstance(exc, psycopg.errors.ForeignKeyViolation) or sqlstate == "23503", (
                "expected a foreign key violation, got "
                + type(exc).__name__ + " (" + repr(sqlstate) + "): " + str(exc)
            )

            rows = conn.execute(
                'SELECT id FROM "' + schema + '".orders WHERE customer_id = 999999'
            ).fetchall()
            assert rows == []
    finally:
        _drop_schema(psycopg, dsn, schema)