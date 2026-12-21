# hotdocs-criterion: sha256:f18695298b4e472f849a2756c6968fe7754a2f8dfdc7d084c615571723975b5c
"""CS-RI-002: on a postgres target, an orders row with an unknown customer_id
is rejected by postgres with a foreign key violation."""

import json
import os
import uuid

import pytest

import deploy_task


DSN_VAR = "DMT_TEST_POSTGRES_DSN"


def _write(path, text):
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(text)


def _build_project(project_dir, dsn, schema):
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
        + "      dsn: " + json.dumps(dsn) + "\n"
        + "      schema: " + json.dumps(schema) + "\n",
    )
    models = os.path.join(project_dir, "models")
    os.makedirs(models)
    _write(
        os.path.join(models, "shop.yml"),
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
            conn.execute("DROP SCHEMA IF EXISTS " + schema + " CASCADE")
    except Exception:
        pass


def test_cs_ri_002_postgres_rejects_orphan_order(tmp_path, capsys):
    dsn = os.environ.get(DSN_VAR)
    if not dsn:
        pytest.skip(DSN_VAR + " is not set")
    psycopg = pytest.importorskip("psycopg")

    schema = "dmt_ri_" + uuid.uuid4().hex[:12]
    project_dir = str(tmp_path / "project")
    os.makedirs(project_dir)
    _build_project(project_dir, dsn, schema)

    try:
        code = deploy_task.main(
            ["apply", "--project-dir", project_dir, "--profiles-dir", project_dir]
        )
        out = capsys.readouterr()
        assert code == 0, "dmt apply failed: " + out.out + out.err

        with psycopg.connect(dsn, autocommit=True) as conn:
            conn.execute(
                "INSERT INTO " + schema + ".customer (id) VALUES (1)"
            )
            with pytest.raises(psycopg.Error) as excinfo:
                conn.execute(
                    "INSERT INTO " + schema + ".orders (id, customer_id) VALUES (1, 99)"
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
                "SELECT COUNT(*) FROM " + schema + ".orders WHERE customer_id = 99"
            ).fetchone()
            assert rows[0] == 0
    finally:
        _drop_schema(psycopg, dsn, schema)