# hotdocs-criterion: sha256:f0015e2040dcc6e7af979adf78eccb025494fddc8810502b027183d3741016cc
import json
import os
import uuid

import pytest

import deploy_task


def _write(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def _build_project(project_dir, dsn, schema):
    _write(project_dir / "dmt_project.yml", "name: shop\nconfig-version: 1\n")
    _write(
        project_dir / "profiles.yml",
        "shop:\n"
        "  target: dev\n"
        "  outputs:\n"
        "    dev:\n"
        "      type: postgres\n"
        "      dsn: " + json.dumps(dsn) + "\n"
        "      schema: " + json.dumps(schema) + "\n",
    )
    _write(
        project_dir / "models" / "shop.yml",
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


def _qident(name):
    return '"' + name.replace('"', '""') + '"'


def test_cs_ri_002_postgres_rejects_orphan_order(tmp_path, capsys):
    dsn = os.environ.get("DMT_TEST_POSTGRES_DSN")
    if not dsn:
        pytest.skip("DMT_TEST_POSTGRES_DSN is not set")
    psycopg = pytest.importorskip("psycopg")

    schema = "dmt_cs_ri_002_" + uuid.uuid4().hex[:12]
    project_dir = tmp_path / "project"
    project_dir.mkdir()
    _build_project(project_dir, dsn, schema)

    try:
        code = deploy_task.main(
            [
                "apply",
                "--project-dir",
                str(project_dir),
                "--profiles-dir",
                str(project_dir),
            ]
        )
        captured = capsys.readouterr()
        assert code == 0, (
            "dmt apply failed with exit code "
            + repr(code)
            + "\nstdout:\n"
            + captured.out
            + "\nstderr:\n"
            + captured.err
        )

        orders = _qident(schema) + "." + _qident("orders")
        with psycopg.connect(dsn, autocommit=True) as conn:
            with pytest.raises(psycopg.errors.ForeignKeyViolation) as excinfo:
                with conn.cursor() as cur:
                    cur.execute(
                        "INSERT INTO " + orders
                        + " (id, customer_id, amount) VALUES (%s, %s, %s)",
                        [1, 99, 5],
                    )
            assert getattr(excinfo.value, "sqlstate", None) == "23503"

            with conn.cursor() as cur:
                cur.execute("SELECT COUNT(*) FROM " + orders)
                (count,) = cur.fetchone()
            assert count == 0
    finally:
        try:
            with psycopg.connect(dsn, autocommit=True) as conn:
                with conn.cursor() as cur:
                    cur.execute(
                        "DROP SCHEMA IF EXISTS " + _qident(schema) + " CASCADE"
                    )
        except Exception:
            pass