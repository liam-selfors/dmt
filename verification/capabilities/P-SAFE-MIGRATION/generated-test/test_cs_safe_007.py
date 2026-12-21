# hotdocs-criterion: sha256:c5e4b50e5c2625ce9296332309daa41e40b972a42d973f4f36e3e9396a159069
"""CS-SAFE-007: deferred constraint validation on postgres.

A foreign key added to a table that already holds an orphan row is added
NOT VALID, is enforced for new rows, leaves the apply partly complete
until the orphan is removed, and then validates on the next apply.
"""

import json
import os
import uuid

import pytest

import deploy_task


DSN_VAR = "DMT_TEST_POSTGRES_DSN"


def _yaml_str(value):
    # A JSON string is a valid double-quoted YAML scalar.
    return json.dumps(str(value))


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
        "      dsn: " + _yaml_str(dsn) + "\n"
        "      schema: " + _yaml_str(schema) + "\n"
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
        text += "        references: " + _yaml_str("ref('customer')") + "\n"
    return text


def _run(capfd, project_dir, verb, *args):
    capfd.readouterr()
    argv = [verb] + list(args) + [
        "--project-dir", project_dir,
        "--profiles-dir", project_dir,
    ]
    code = deploy_task.main(argv)
    captured = capfd.readouterr()
    return code, captured.out + captured.err


def test_cs_safe_007_deferred_foreign_key_validation(tmp_path, capfd):
    dsn = os.environ.get(DSN_VAR)
    if not dsn:
        pytest.skip(DSN_VAR + " is not set")
    psycopg = pytest.importorskip("psycopg")

    schema = "dmt_cs_safe_007_" + uuid.uuid4().hex[:10]
    project_dir = str(tmp_path / "project")
    os.makedirs(os.path.join(project_dir, "models"))
    _write(os.path.join(project_dir, "dmt_project.yml"), _project_yml())
    _write(os.path.join(project_dir, "profiles.yml"), _profiles_yml(dsn, schema))
    model_path = os.path.join(project_dir, "models", "shop.yml")
    _write(model_path, _model_yml(with_reference=False))

    admin = psycopg.connect(dsn, autocommit=True)
    try:
        # Given: the project applied.
        code, out = _run(capfd, project_dir, "apply")
        assert code == 0, out

        # Rows: customer (1), orders (1, 99) -- an orphan.
        admin.execute('INSERT INTO "' + schema + '"."customer" (id) VALUES (1)')
        admin.execute(
            'INSERT INTO "' + schema + '"."orders" (id, customer_id) VALUES (1, 99)'
        )

        # orders.customer_id now references customer.
        _write(model_path, _model_yml(with_reference=True))

        # When: dmt plan.
        code, plan_out = _run(capfd, project_dir, "plan")
        assert "NOT VALID" in plan_out, plan_out
        assert "VALIDATE CONSTRAINT" in plan_out, plan_out

        # Then dmt apply: partly complete, exit 1.
        code, apply_out = _run(capfd, project_dir, "apply")
        assert code == 1, apply_out
        assert "Apply partly complete" in apply_out, apply_out

        # The constraint is in place: a new orphan is rejected.
        with pytest.raises(psycopg.Error) as excinfo:
            admin.execute(
                'INSERT INTO "' + schema + '"."orders" (id, customer_id) VALUES (2, 98)'
            )
        err = excinfo.value
        sqlstate = getattr(err, "sqlstate", None)
        is_fk = sqlstate == "23503" or isinstance(
            err, getattr(psycopg.errors, "ForeignKeyViolation", ())
        )
        assert is_fk, "expected a foreign key violation, got " + repr(err)

        # dmt plan --detailed-exitcode: validation still pending.
        code, plan2_out = _run(capfd, project_dir, "plan", "--detailed-exitcode")
        assert code == 2, plan2_out
        assert "VALIDATE CONSTRAINT" in plan2_out, plan2_out

        # Remove the orphan and apply again.
        admin.execute(
            'DELETE FROM "' + schema + '"."orders" WHERE id = 1 AND customer_id = 99'
        )
        code, apply2_out = _run(capfd, project_dir, "apply")
        assert code == 0, apply2_out
        assert "Converged" in apply2_out, apply2_out
    finally:
        try:
            admin.execute('DROP SCHEMA IF EXISTS "' + schema + '" CASCADE')
        finally:
            admin.close()