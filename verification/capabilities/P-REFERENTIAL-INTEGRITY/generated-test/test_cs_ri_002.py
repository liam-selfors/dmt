# hotdocs-criterion: sha256:53204d5075de03b8861c8ab15a73897c646ffe8632cedca37347bee14bcdd832
"""CS-RI-002: on a postgres target, inserting an orders row whose
customer_id has no customer row is rejected with a foreign key violation."""

import json
import os
import uuid

import pytest

import deploy_task


DSN_VAR = "DMT_TEST_POSTGRES_DSN"


def _write(path, text):
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(text)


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
    models = os.path.join(project_dir, "models")
    os.makedirs(models)
    _write(
        os.path.join(models, "shop.yml"),
        "version: 1\n"
        "entities:\n"
        "  - name: customer\n"
        "    columns:\n"
        "      - {name: id, type: bigint, primary_key: true}\n"
        "  - name: orders\n"
        "    columns:\n"
        "      - {name: id, type: bigint, primary_key: true}\n"
        "      - {name: customer_id, type: bigint, references: \"ref('customer')\"}\n"
        "      - {name: amount, type: \"decimal(12,2)\"}\n",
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
    _make_project(project_dir, dsn, schema)

    try:
        code = deploy_task.main(
            ["apply", "--project-dir", project_dir, "--profiles-dir", project_dir]
        )
        out = capsys.readouterr()
        assert code == 0, "apply failed:\n" + out.out + "\n" + out.err

        with psycopg.connect(dsn, autocommit=True) as conn:
            rows = conn.execute(
                "SELECT table_name FROM information_schema.tables "
                "WHERE table_schema = %s",
                [schema],
            ).fetchall()
            tables = {r[0].lower() for r in rows}
            assert "orders" in tables and "customer" in tables, (
                "tables not deployed to schema " + schema + ": " + repr(tables)
            )

            with pytest.raises(psycopg.Error) as excinfo:
                conn.execute(
                    'INSERT INTO "' + schema + '".orders (id, customer_id, amount) '
                    "VALUES (1, 99, 5)"
                )
            err = excinfo.value
            assert isinstance(err, psycopg.errors.ForeignKeyViolation) or (
                getattr(err, "sqlstate", None) == "23503"
            ), "expected a foreign key violation, got " + repr(err)

            count = conn.execute(
                'SELECT COUNT(*) FROM "' + schema + '".orders'
            ).fetchone()[0]
            assert count == 0
    finally:
        _drop_schema(psycopg, dsn, schema)