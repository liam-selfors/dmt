# hotdocs-criterion: sha256:02d9d21c06830b7b7bc3c42cac3d7e53825c6b75ebc82daaecd68a7eb5a6a4e8
"""CS-SAFE-007: with constraint_validation: deferred on postgres, a foreign
key added to a table holding an orphan row is added NOT VALID (so it is in
place for new rows), its validation fails after the rest of the apply has
committed ("Apply partly complete", exit 1), the next plan still shows the
VALIDATE CONSTRAINT step, and once the orphan is deleted a second apply
converges."""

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
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(text)


def _project_yml():
    return (
        "name: shop\n"
        "config-version: 1\n"
        "defaults:\n"
        "  constraint_validation: deferred\n"
    )


def _profiles_yml(dsn, schema):
    return (
        "shop:\n"
        "  target: dev\n"
        "  outputs:\n"
        "    dev:\n"
        "      type: postgres\n"
        "      dsn: " + _q(dsn) + "\n"
        "      schema: " + _q(schema) + "\n"
    )


def _model_yml(with_reference):
    text = (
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
    if with_reference:
        text += "        references: " + _q("ref('customer')") + "\n"
    return text


def _run(capsys, project_dir, verb, *args):
    capsys.readouterr()
    argv = [verb] + list(args) + [
        "--project-dir", project_dir,
        "--profiles-dir", project_dir,
    ]
    code = deploy_task.main(argv)
    captured = capsys.readouterr()
    return code, captured.out + captured.err


@pytest.fixture
def pg():
    dsn = os.environ.get(DSN_VAR)
    if not dsn:
        pytest.skip(DSN_VAR + " is not set")
    psycopg = pytest.importorskip("psycopg")
    schema = "dmt_cs_safe_007_" + uuid.uuid4().hex[:12]
    conn = psycopg.connect(dsn, autocommit=True)
    try:
        yield psycopg, conn, dsn, schema
    finally:
        try:
            conn.execute('DROP SCHEMA IF EXISTS "' + schema + '" CASCADE')
        finally:
            conn.close()


def test_cs_safe_007_deferred_foreign_key_validation(pg, tmp_path, capsys):
    psycopg, conn, dsn, schema = pg
    project_dir = str(tmp_path)
    os.makedirs(os.path.join(project_dir, "models"))
    _write(os.path.join(project_dir, "dmt_project.yml"), _project_yml())
    _write(os.path.join(project_dir, "profiles.yml"), _profiles_yml(dsn, schema))
    model_path = os.path.join(project_dir, "models", "shop.yml")
    _write(model_path, _model_yml(with_reference=False))

    # Given: the project is applied.
    code, out = _run(capsys, project_dir, "apply")
    assert code == 0, out

    # Rows, including an orphan order (customer 99 does not exist).
    rel_customer = '"' + schema + '".customer'
    rel_orders = '"' + schema + '".orders'
    conn.execute("INSERT INTO " + rel_customer + " (id) VALUES (1)")
    conn.execute("INSERT INTO " + rel_orders + " (id, customer_id) VALUES (1, 99)")

    # orders.customer_id now references customer.
    _write(model_path, _model_yml(with_reference=True))

    # When: dmt plan
    code, plan_out = _run(capsys, project_dir, "plan")
    assert "NOT VALID" in plan_out, plan_out
    assert "VALIDATE CONSTRAINT" in plan_out, plan_out

    # Then dmt apply: the validation fails after the rest has committed.
    code, apply_out = _run(capsys, project_dir, "apply")
    assert code == 1, apply_out
    assert "Apply partly complete" in apply_out, apply_out

    # The constraint is in place for new rows.
    with pytest.raises(psycopg.Error) as excinfo:
        conn.execute(
            "INSERT INTO " + rel_orders + " (id, customer_id) VALUES (2, 98)"
        )
    exc = excinfo.value
    is_fk_violation = (
        isinstance(exc, psycopg.errors.ForeignKeyViolation)
        or getattr(exc, "sqlstate", None) == "23503"
    )
    assert is_fk_violation, repr(exc)

    # The validation is still pending.
    code, plan2_out = _run(capsys, project_dir, "plan", "--detailed-exitcode")
    assert code == 2, plan2_out
    assert "VALIDATE CONSTRAINT" in plan2_out, plan2_out

    # Remove the orphan and apply again.
    conn.execute("DELETE FROM " + rel_orders + " WHERE id = 1 AND customer_id = 99")
    code, apply2_out = _run(capsys, project_dir, "apply")
    assert code == 0, apply2_out
    assert "Converged" in apply2_out, apply2_out