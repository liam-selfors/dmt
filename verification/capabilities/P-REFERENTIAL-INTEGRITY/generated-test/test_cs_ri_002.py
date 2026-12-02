# hotdocs-criterion: sha256:98e2c8efbc17b82bf9846e4913f98d90b2cbeec5fdf8a0db7256f439a70ab5e5
"""CS-RI-002: on a postgres target, a foreign key declared in the model is
enforced natively, so postgres rejects an orders row whose customer_id has
no customer row with a foreign key violation."""

import json
import os
import uuid

import pytest

import deploy_task


DSN_VAR = "DMT_TEST_POSTGRES_DSN"


def _q(value):
    # A JSON string is a valid YAML double-quoted scalar.
    return json.dumps(value)


def _write(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(text)


def _write_project(project_dir, dsn, schema):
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
        "      dsn: " + _q(dsn) + "\n"
        "      schema: " + _q(schema) + "\n",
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


def _ident(name):
    return '"' + name.replace('"', '""') + '"'


@pytest.fixture
def pg():
    dsn = os.environ.get(DSN_VAR)
    if not dsn:
        pytest.skip(DSN_VAR + " is not set")
    psycopg = pytest.importorskip("psycopg")
    schema = "dmt_ri_" + uuid.uuid4().hex[:12]
    conn = psycopg.connect(dsn, autocommit=True)
    try:
        yield psycopg, conn, dsn, schema
    finally:
        try:
            conn.execute("DROP SCHEMA IF EXISTS " + _ident(schema) + " CASCADE")
        finally:
            conn.close()


def test_cs_ri_002_postgres_rejects_orphan_order_with_fk_violation(pg, tmp_path, capsys):
    psycopg, conn, dsn, schema = pg
    project_dir = str(tmp_path / "project")
    os.makedirs(project_dir)
    _write_project(project_dir, dsn, schema)

    rc = deploy_task.main(
        ["apply", "--project-dir", project_dir, "--profiles-dir", project_dir]
    )
    out = capsys.readouterr()
    assert rc == 0, "dmt apply failed:\n" + out.out + "\n" + out.err

    customer = _ident(schema) + "." + _ident("customer")
    orders = _ident(schema) + "." + _ident("orders")

    # Sanity: a row whose customer exists is accepted, so the rejection
    # below is due to the foreign key and nothing else.
    conn.execute("INSERT INTO " + customer + " (id) VALUES (1)")
    conn.execute(
        "INSERT INTO " + orders + " (id, customer_id, amount) VALUES (1, 1, 5)"
    )

    with pytest.raises(psycopg.Error) as excinfo:
        conn.execute(
            "INSERT INTO " + orders + " (id, customer_id, amount) VALUES (2, 99, 5)"
        )

    err = excinfo.value
    assert isinstance(err, psycopg.errors.ForeignKeyViolation) or getattr(
        err, "sqlstate", None
    ) == "23503", "expected a foreign key violation, got: " + repr(err)

    rows = conn.execute(
        "SELECT COUNT(*) FROM " + orders + " WHERE customer_id = 99"
    ).fetchone()
    assert rows[0] == 0