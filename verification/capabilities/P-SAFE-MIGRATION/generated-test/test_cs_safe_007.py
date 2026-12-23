# hotdocs-criterion: sha256:c46be219ca44703185de53677be351c48a78e950ee0b612520287efee55a9a11
"""CS-SAFE-007: deferred constraint validation on postgres.

A foreign key added to an existing table with violating rows is added
NOT VALID, the apply is partly complete (exit 1), the constraint is
nevertheless enforced for new rows, the plan still shows the pending
VALIDATE CONSTRAINT, and once the violating row is gone the apply
converges.
"""

import json
import os
import uuid
from pathlib import Path

import pytest

import deploy_task


DSN_VAR = "DMT_TEST_POSTGRES_DSN"


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


MODEL_BASE = (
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

MODEL_WITH_FK = MODEL_BASE + "        references: \"ref('customer')\"\n"


def _write_project(project_dir, dsn, schema):
    project_dir = Path(project_dir)
    (project_dir / "models").mkdir(parents=True, exist_ok=True)
    (project_dir / "dmt_project.yml").write_text(
        "name: shop\n"
        "config-version: 1\n"
        "defaults:\n"
        "  constraint_validation: deferred\n"
    )
    (project_dir / "profiles.yml").write_text(
        "shop:\n"
        "  target: dev\n"
        "  outputs:\n"
        "    dev:\n"
        "      type: postgres\n"
        "      dsn: " + json.dumps(dsn) + "\n"
        "      schema: " + json.dumps(schema) + "\n"
    )
    (project_dir / "models" / "shop.yml").write_text(MODEL_BASE)


def _run(capfd, project_dir, verb, *args):
    capfd.readouterr()
    argv = [verb] + list(args) + [
        "--project-dir",
        str(project_dir),
        "--profiles-dir",
        str(project_dir),
    ]
    code = deploy_task.main(argv)
    out, err = capfd.readouterr()
    return code, out + err


@pytest.fixture
def pg():
    dsn = os.environ.get(DSN_VAR)
    if not dsn:
        pytest.skip(DSN_VAR + " is not set")
    psycopg = pytest.importorskip("psycopg")
    schema = "dmt_cs_safe_007_" + uuid.uuid4().hex[:10]
    conn = psycopg.connect(dsn, autocommit=True)
    try:
        yield psycopg, conn, dsn, schema
    finally:
        try:
            conn.execute('DROP SCHEMA IF EXISTS "' + schema + '" CASCADE')
        finally:
            conn.close()


def _is_fk_violation(psycopg, exc):
    fk_cls = getattr(getattr(psycopg, "errors", None), "ForeignKeyViolation", None)
    if fk_cls is not None and isinstance(exc, fk_cls):
        return True
    sqlstate = getattr(exc, "sqlstate", None)
    if sqlstate is None:
        diag = getattr(exc, "diag", None)
        sqlstate = getattr(diag, "sqlstate", None) if diag is not None else None
    if sqlstate == "23503":
        return True
    return "foreign key" in str(exc).lower()


def test_cs_safe_007_deferred_foreign_key_validation(pg, tmp_path, capfd):
    psycopg, conn, dsn, schema = pg
    project_dir = tmp_path / "project"
    _write_project(project_dir, dsn, schema)

    # Given: the project without the foreign key, applied.
    code, output = _run(capfd, project_dir, "apply")
    assert code == 0, output

    # Rows: customer (1), orders (1, 99) -- 99 has no customer.
    conn.execute('INSERT INTO "' + schema + '".customer (id) VALUES (1)')
    conn.execute(
        'INSERT INTO "' + schema + '".orders (id, customer_id) VALUES (1, 99)'
    )

    # orders.customer_id now references customer.
    (project_dir / "models" / "shop.yml").write_text(MODEL_WITH_FK)

    # When: dmt plan
    plan_code, plan_out = _run(capfd, project_dir, "plan")
    assert "NOT VALID" in plan_out, plan_out
    assert "VALIDATE CONSTRAINT" in plan_out, plan_out

    # Then dmt apply: partly complete, exit 1.
    apply_code, apply_out = _run(capfd, project_dir, "apply")
    assert apply_code == 1, apply_out
    assert "Apply partly complete" in apply_out, apply_out

    # Inserting (2, 98) fails: the constraint is in place (NOT VALID still
    # checks new rows).
    with pytest.raises(Exception) as excinfo:
        conn.execute(
            'INSERT INTO "' + schema + '".orders (id, customer_id) VALUES (2, 98)'
        )
    assert _is_fk_violation(psycopg, excinfo.value), repr(excinfo.value)

    # The plan still has the pending validation.
    plan2_code, plan2_out = _run(capfd, project_dir, "plan", "--detailed-exitcode")
    assert plan2_code == 2, plan2_out
    assert "VALIDATE CONSTRAINT" in plan2_out, plan2_out

    # Remove the violating row and apply again.
    conn.execute('DELETE FROM "' + schema + '".orders WHERE id = 1')
    apply2_code, apply2_out = _run(capfd, project_dir, "apply")
    assert apply2_code == 0, apply2_out
    assert "Converged" in apply2_out, apply2_out