# hotdocs-criterion: sha256:4c5d468c649497a6e7ac830b614366af1c68383a507c9a4532dfb5adc9d0bb54
import os
import uuid

import pytest

import deploy_task


MODEL_YAML = (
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
)


def _yaml_str(value):
    # Single-quoted YAML scalar: embedded single quotes are doubled.
    return "'" + str(value).replace("'", "''") + "'"


def _write_project(project_dir, dsn, schema):
    (project_dir / "dmt_project.yml").write_text(
        "name: shop\n" + "config-version: 1\n"
    )
    (project_dir / "profiles.yml").write_text(
        "shop:\n"
        + "  target: dev\n"
        + "  outputs:\n"
        + "    dev:\n"
        + "      type: postgres\n"
        + "      dsn: " + _yaml_str(dsn) + "\n"
        + "      schema: " + schema + "\n"
    )
    models = project_dir / "models"
    models.mkdir()
    (models / "shop.yml").write_text(MODEL_YAML)


def test_cs_ri_002_postgres_rejects_orphan_order(tmp_path, capsys):
    dsn = os.environ.get("DMT_TEST_POSTGRES_DSN")
    if not dsn:
        pytest.skip("DMT_TEST_POSTGRES_DSN is not set")
    psycopg = pytest.importorskip("psycopg")

    schema = "dmt_ri_" + uuid.uuid4().hex[:12]
    project_dir = tmp_path / "shop"
    project_dir.mkdir()
    _write_project(project_dir, dsn, schema)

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

        with psycopg.connect(dsn, autocommit=True) as conn:
            with conn.cursor() as cur:
                # Sanity: a valid customer and order are accepted.
                cur.execute(
                    "INSERT INTO " + schema + ".customer (id) VALUES (1)"
                )
                cur.execute(
                    "INSERT INTO "
                    + schema
                    + ".orders (id, customer_id) VALUES (1, 1)"
                )

                # An order whose customer_id has no customer row is rejected.
                with pytest.raises(psycopg.Error) as excinfo:
                    cur.execute(
                        "INSERT INTO "
                        + schema
                        + ".orders (id, customer_id) VALUES (2, 999999)"
                    )
                err = excinfo.value
                assert getattr(err, "sqlstate", None) == "23503" or isinstance(
                    err, psycopg.errors.ForeignKeyViolation
                ), "expected a foreign key violation, got " + repr(err)

                cur.execute(
                    "SELECT COUNT(*) FROM "
                    + schema
                    + ".orders WHERE customer_id = 999999"
                )
                assert cur.fetchone()[0] == 0
    finally:
        try:
            with psycopg.connect(dsn, autocommit=True) as conn:
                with conn.cursor() as cur:
                    cur.execute("DROP SCHEMA IF EXISTS " + schema + " CASCADE")
        except Exception:
            pass