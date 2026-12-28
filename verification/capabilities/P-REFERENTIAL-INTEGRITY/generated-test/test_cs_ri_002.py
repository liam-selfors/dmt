# hotdocs-criterion: sha256:86e0b156708358542686fe68042b17991bd58721e41157dfd7b8b83a666f1f93
"""CS-RI-002: on a postgres target, an orphan order is rejected natively.

Given the same project (orders references customer) applied to a postgres
target, when a row with an unknown customer_id is inserted into orders,
postgres rejects the insert with a foreign key violation.
"""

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
    _write(
        os.path.join(project_dir, "models", "shop.yml"),
        "version: 1\n"
        "entities:\n"
        "  - name: customer\n"
        "    columns:\n"
        "      - name: id\n"
        "        type: bigint\n"
        "        primary_key: true\n"
        "  - name: orders\n"
        "    columns:\n"
        "      - name: id\n"
        "        type: bigint\n"
        "        primary_key: true\n"
        "      - name: customer_id\n"
        "        type: bigint\n"
        "        references: \"ref('customer')\"\n"
        "      - name: amount\n"
        "        type: \"decimal(12,2)\"\n",
    )


def test_cs_ri_002_postgres_rejects_orphan_order(tmp_path, capsys):
    dsn = os.environ.get(DSN_VAR)
    if not dsn:
        pytest.skip(DSN_VAR + " is not set")
    psycopg = pytest.importorskip("psycopg")
    from psycopg import sql as pgsql

    schema = "dmt_cs_ri_002_" + uuid.uuid4().hex[:12]
    project_dir = str(tmp_path / "project")
    os.makedirs(project_dir)
    _build_project(project_dir, dsn, schema)

    try:
        code = deploy_task.main(
            [
                "apply",
                "--project-dir",
                project_dir,
                "--profiles-dir",
                project_dir,
            ]
        )
        out = capsys.readouterr()
        assert code == 0, (
            "dmt apply failed with exit code "
            + repr(code)
            + "\nstdout:\n"
            + out.out
            + "\nstderr:\n"
            + out.err
        )

        with psycopg.connect(dsn, autocommit=True) as conn:
            orders = pgsql.Identifier(schema, "orders")
            with pytest.raises(psycopg.errors.ForeignKeyViolation) as excinfo:
                conn.execute(
                    pgsql.SQL(
                        "INSERT INTO {} (id, customer_id, amount) VALUES (%s, %s, %s)"
                    ).format(orders),
                    [1, 99, 5],
                )
            assert excinfo.value.sqlstate == "23503"

            remaining = conn.execute(
                pgsql.SQL("SELECT COUNT(*) FROM {}").format(orders)
            ).fetchone()[0]
            assert remaining == 0
    finally:
        try:
            with psycopg.connect(dsn, autocommit=True) as conn:
                conn.execute(
                    pgsql.SQL("DROP SCHEMA IF EXISTS {} CASCADE").format(
                        pgsql.Identifier(schema)
                    )
                )
        except Exception:
            pass