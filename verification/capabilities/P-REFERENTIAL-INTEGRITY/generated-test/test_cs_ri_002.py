# hotdocs-criterion: sha256:ec89dc3cbd05bbed9ad3aef53556cb1defd0a2a222447b040abdcb2241a1b6c3
import json
import os
import uuid

import pytest

import deploy_task


MODEL_YML = (
    "version: 1\n"
    "entities:\n"
    "  - name: customer\n"
    "    columns:\n"
    "      - name: id\n"
    "        type: bigint\n"
    "        primary_key: true\n"
    "      - name: email\n"
    "        type: string(320)\n"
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
        "      schema: " + schema + "\n"
    )
    with open(os.path.join(project_dir, "profiles.yml"), "w") as fh:
        fh.write(profiles)
    models_dir = os.path.join(project_dir, "models")
    os.makedirs(models_dir, exist_ok=True)
    with open(os.path.join(models_dir, "shop.yml"), "w") as fh:
        fh.write(MODEL_YML)


def _run(verb_args, project_dir):
    argv = list(verb_args) + [
        "--project-dir", project_dir,
        "--profiles-dir", project_dir,
    ]
    return deploy_task.main(argv)


def test_cs_ri_002_postgres_rejects_orphan_order(tmp_path, capsys):
    dsn = os.environ.get("DMT_TEST_POSTGRES_DSN")
    if not dsn:
        pytest.skip("DMT_TEST_POSTGRES_DSN is not set")
    psycopg = pytest.importorskip("psycopg")

    schema = "dmt_cs_ri_002_" + uuid.uuid4().hex[:12]
    project_dir = str(tmp_path.resolve())
    _write_project(project_dir, dsn, schema)

    conn = psycopg.connect(dsn, autocommit=True)
    try:
        code = _run(["apply"], project_dir)
        captured = capsys.readouterr()
        assert code == 0, (
            "dmt apply failed with exit " + repr(code)
            + "\nstdout:\n" + captured.out + "\nstderr:\n" + captured.err
        )

        # A valid parent/child pair is accepted, so the tables are live.
        conn.execute(
            "INSERT INTO " + schema + ".customer (id, email) VALUES (1, 'a@example.com')"
        )
        conn.execute(
            "INSERT INTO " + schema + ".orders (id, customer_id, amount) VALUES (1, 1, 5)"
        )

        # A row whose customer_id has no customer row is rejected.
        with pytest.raises(psycopg.Error) as excinfo:
            conn.execute(
                "INSERT INTO " + schema
                + ".orders (id, customer_id, amount) VALUES (2, 999999, 5)"
            )
        err = excinfo.value
        sqlstate = getattr(err, "sqlstate", None)
        assert sqlstate == "23503" or isinstance(
            err, psycopg.errors.ForeignKeyViolation
        ), "expected a foreign key violation, got " + repr(sqlstate) + ": " + str(err)

        rows = conn.execute(
            "SELECT COUNT(*) FROM " + schema + ".orders WHERE customer_id = 999999"
        ).fetchone()
        assert rows[0] == 0
    finally:
        try:
            conn.execute("DROP SCHEMA IF EXISTS " + schema + " CASCADE")
        finally:
            conn.close()