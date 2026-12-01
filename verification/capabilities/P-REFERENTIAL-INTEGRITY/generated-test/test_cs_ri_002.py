# hotdocs-criterion: sha256:6662b55a90d6abac99e6560c450b5d8471133318564e092950ff62e163b183a1
"""CS-RI-002: on postgres, a foreign key declared with `references` is
enforced natively, so inserting an orders row whose customer_id has no
customer row is rejected by postgres with a foreign key violation."""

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
        "      schema: " + schema + "\n",
    )
    os.makedirs(os.path.join(project_dir, "models"), exist_ok=True)
    _write(
        os.path.join(project_dir, "models", "shop.yml"),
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
        "        references: \"ref('customer')\"\n",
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
    project_dir = str(tmp_path)
    _make_project(project_dir, dsn, schema)

    try:
        rc = deploy_task.main(
            ["apply", "--project-dir", project_dir, "--profiles-dir", project_dir]
        )
        out = capsys.readouterr()
        assert rc == 0, "dmt apply failed: " + out.out + out.err

        with psycopg.connect(dsn, autocommit=True) as conn:
            # Sanity: a valid customer and a matching order are accepted.
            conn.execute(
                "INSERT INTO " + schema + ".customer (id, name) VALUES (1, 'a')"
            )
            conn.execute(
                "INSERT INTO " + schema + ".orders (id, customer_id) VALUES (1, 1)"
            )

            # The orphan row must be rejected with a foreign key violation.
            with pytest.raises(psycopg.Error) as excinfo:
                conn.execute(
                    "INSERT INTO " + schema
                    + ".orders (id, customer_id) VALUES (2, 999999)"
                )
            err = excinfo.value
            sqlstate = getattr(err, "sqlstate", None)
            if sqlstate is None and getattr(err, "diag", None) is not None:
                sqlstate = err.diag.sqlstate
            assert sqlstate == "23503", (
                "expected foreign_key_violation (23503), got "
                + repr(sqlstate) + ": " + str(err)
            )
            assert isinstance(err, psycopg.errors.ForeignKeyViolation)

            rows = conn.execute(
                "SELECT COUNT(*) FROM " + schema + ".orders WHERE customer_id = 999999"
            ).fetchone()
            assert rows[0] == 0
    finally:
        _drop_schema(psycopg, dsn, schema)