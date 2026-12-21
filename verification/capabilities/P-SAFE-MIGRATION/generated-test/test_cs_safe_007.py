# hotdocs-criterion: sha256:1c3b0eacf0e6d3307ce9fb0740868a92050a86b468b2bed160a2087b164935bd
"""CS-SAFE-007: deferred constraint validation on postgres.

A foreign key added to an existing table with constraint_validation:
deferred is added NOT VALID and validated after the rest of the apply
commits; when existing rows violate it, the apply is partly complete,
the constraint still guards new rows, and a later apply converges once
the violating row is gone.
"""

import json
import os
import uuid

import pytest

import deploy_task


DSN_VAR = "DMT_TEST_POSTGRES_DSN"


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _qi(name):
    return '"' + name.replace('"', '""') + '"'


def _write(path, text):
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(text)


BASE_MODEL = (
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
)

FK_MODEL = BASE_MODEL + "        references: \"ref('customer')\"\n"


def _run(capfd, verb, project_dir, *args):
    capfd.readouterr()
    argv = [verb] + list(args) + [
        "--project-dir", str(project_dir),
        "--profiles-dir", str(project_dir),
    ]
    code = deploy_task.main(argv)
    captured = capfd.readouterr()
    return code, captured.out + captured.err


@pytest.fixture
def pg_project(tmp_path):
    dsn = os.environ.get(DSN_VAR)
    if not dsn:
        pytest.skip(DSN_VAR + " is not set")
    psycopg = pytest.importorskip("psycopg")

    schema = "dmt_cs_safe_007_" + uuid.uuid4().hex[:10]
    project_dir = tmp_path / "project"
    project_dir.mkdir()
    (project_dir / "models").mkdir()

    _write(
        str(project_dir / "dmt_project.yml"),
        "name: shop\n"
        "config-version: 1\n"
        "defaults:\n"
        "  constraint_validation: deferred\n",
    )
    _write(
        str(project_dir / "profiles.yml"),
        "shop:\n"
        "  target: dev\n"
        "  outputs:\n"
        "    dev:\n"
        "      type: postgres\n"
        "      dsn: " + json.dumps(dsn) + "\n"
        "      schema: " + json.dumps(schema) + "\n",
    )
    _write(str(project_dir / "models" / "shop.yml"), BASE_MODEL)

    conn = psycopg.connect(dsn, autocommit=True)
    try:
        yield {
            "dir": project_dir,
            "schema": schema,
            "conn": conn,
            "psycopg": psycopg,
        }
    finally:
        try:
            conn.execute("DROP SCHEMA IF EXISTS " + _qi(schema) + " CASCADE")
        finally:
            conn.close()


def test_cs_safe_007_deferred_foreign_key_validation(pg_project, capfd):
    project_dir = pg_project["dir"]
    schema = pg_project["schema"]
    conn = pg_project["conn"]
    psycopg = pg_project["psycopg"]
    customer = _qi(schema) + "." + _qi("customer")
    orders = _qi(schema) + "." + _qi("orders")

    # Given: the project without the foreign key, applied.
    code, out = _run(capfd, "apply", project_dir)
    assert code == 0, "initial apply failed:\n" + out

    # Rows: one customer, and an order pointing at a missing customer.
    conn.execute("INSERT INTO " + customer + " (id) VALUES (1)")
    conn.execute("INSERT INTO " + orders + " (id, customer_id) VALUES (1, 99)")

    # orders.customer_id now references customer.
    _write(str(project_dir / "models" / "shop.yml"), FK_MODEL)

    # When: dmt plan.
    code, plan_out = _run(capfd, "plan", project_dir)
    assert "NOT VALID" in plan_out, plan_out
    assert "VALIDATE CONSTRAINT" in plan_out, plan_out

    # Then dmt apply: the validation fails on the orphan row.
    code, apply_out = _run(capfd, "apply", project_dir)
    assert code == 1, "first apply exit " + repr(code) + ":\n" + apply_out
    assert "Apply partly complete" in apply_out, apply_out

    # The constraint is in place (NOT VALID still checks new rows).
    with pytest.raises(psycopg.Error) as excinfo:
        conn.execute(
            "INSERT INTO " + orders + " (id, customer_id) VALUES (2, 98)"
        )
    err = excinfo.value
    sqlstate = getattr(err, "sqlstate", None)
    assert sqlstate == "23503" or isinstance(
        err, psycopg.errors.ForeignKeyViolation
    ), "expected a foreign key violation, got " + repr(err)

    # The plan still has the validation to do.
    code, plan2_out = _run(capfd, "plan", project_dir, "--detailed-exitcode")
    assert code == 2, "plan exit " + repr(code) + ":\n" + plan2_out
    assert "VALIDATE CONSTRAINT" in plan2_out, plan2_out

    # Remove the orphan and apply again.
    conn.execute("DELETE FROM " + orders + " WHERE id = 1")
    code, apply2_out = _run(capfd, "apply", project_dir)
    assert code == 0, "second apply exit " + repr(code) + ":\n" + apply2_out
    assert "Converged" in apply2_out, apply2_out