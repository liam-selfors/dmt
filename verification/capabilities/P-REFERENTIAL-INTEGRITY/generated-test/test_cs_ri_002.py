# hotdocs-criterion: sha256:4d0d3032cd96a7c9533b70f5711713b475d29b9fc2d563cc6e550aaf7717aa2e
"""CS-RI-002: on a postgres target, a foreign key declared in the model is
enforced natively, so inserting an order whose customer_id has no customer
row is rejected by postgres with a foreign key violation."""

import json
import os
import uuid

import pytest

import deploy_task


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
        + "      dsn: " + json.dumps(dsn) + "\n"
        + "      schema: " + json.dumps(schema) + "\n",
    )
    models_dir = os.path.join(project_dir, "models")
    os.makedirs(models_dir)
    _write(
        os.path.join(models_dir, "shop.yml"),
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

        with psycopg.connect(dsn, autocommit=True) as conn:
            # A valid parent row, so the orphan is the only possible cause.
            conn.execute(
                'INSERT INTO "' + schema + '".customer (id) VALUES (%s)', [1]
            )
            conn.execute(
                'INSERT INTO "' + schema + '".orders (id, customer_id, amount) '
                + "VALUES (%s, %s, %s)",
                [1, 1, 5],
            )

            with pytest.raises(psycopg.Error) as excinfo:
                conn.execute(
                    'INSERT INTO "' + schema + '".orders (id, customer_id, amount) '
                    + "VALUES (%s, %s, %s)",
                    [2, 99, 5],
                )

            err = excinfo.value
            sqlstate = getattr(err, "sqlstate", None)
            if sqlstate is None:
                diag = getattr(err, "diag", None)
                sqlstate = getattr(diag, "sqlstate", None) if diag is not None else None
            assert sqlstate == "23503" or isinstance(
                err, psycopg.errors.ForeignKeyViolation
            ), "expected a foreign key violation, got " + repr(err)

            rows = conn.execute(
                'SELECT id FROM "' + schema + '".orders WHERE customer_id = %s',
                [99],
            ).fetchall()
            assert rows == []
    finally:
        _drop_schema(psycopg, dsn, schema)