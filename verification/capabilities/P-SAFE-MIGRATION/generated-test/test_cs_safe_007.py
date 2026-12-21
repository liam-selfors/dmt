# hotdocs-criterion: sha256:aae69d73640c8d891f7cdb7e49d88e5b42bdcc7892e6c1bf94393ef2a51c0bba
"""CS-SAFE-007: deferred constraint validation on postgres.

A foreign key added to a table that already holds an orphan row is added
NOT VALID, so it is enforced for new rows at once; its validation runs
after the rest of the apply commits, fails on the orphan, and leaves the
apply partly complete until the orphan is removed.
"""

import json
import os
import uuid

import pytest

import deploy_task


DSN_ENV = "DMT_TEST_POSTGRES_DSN"


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _write(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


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
        "      dsn: " + json.dumps(dsn) + "\n"
        "      schema: " + json.dumps(schema) + "\n"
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
        text += "        references: \"ref('customer')\"\n"
    return text


def _run(capfd, project_dir, verb, *args):
    capfd.readouterr()
    argv = [verb] + list(args) + [
        "--project-dir",
        str(project_dir),
        "--profiles-dir",
        str(project_dir),
    ]
    code = deploy_task.main(argv)
    captured = capfd.readouterr()
    return code, captured.out + captured.err


def test_cs_safe_007_deferred_foreign_key_validation(tmp_path, capfd):
    dsn = os.environ.get(DSN_ENV)
    if not dsn:
        pytest.skip(DSN_ENV + " is not set")
    psycopg = pytest.importorskip("psycopg")

    schema = "dmt_cs_safe_007_" + uuid.uuid4().hex[:10]
    project_dir = tmp_path / "shop"
    project_dir.mkdir()
    _write(project_dir / "dmt_project.yml", _project_yml())
    _write(project_dir / "profiles.yml", _profiles_yml(dsn, schema))
    model_path = project_dir / "models" / "shop.yml"
    _write(model_path, _model_yml(with_reference=False))

    conn = psycopg.connect(dsn, autocommit=True)
    try:
        # Given: the project applied without the foreign key.
        code, out = _run(capfd, project_dir, "apply")
        assert code == 0, out

        q_customer = '"' + schema + '"."customer"'
        q_orders = '"' + schema + '"."orders"'
        conn.execute("INSERT INTO " + q_customer + " (id) VALUES (1)")
        conn.execute(
            "INSERT INTO " + q_orders + " (id, customer_id) VALUES (1, 99)"
        )

        # orders.customer_id now references customer.
        _write(model_path, _model_yml(with_reference=True))

        # When: dmt plan.
        code, plan_out = _run(capfd, project_dir, "plan")
        assert "NOT VALID" in plan_out, plan_out
        assert "VALIDATE CONSTRAINT" in plan_out, plan_out

        # dmt apply: the constraint is added, its validation fails.
        code, apply_out = _run(capfd, project_dir, "apply")
        assert code == 1, apply_out
        assert "Apply partly complete" in apply_out, apply_out

        # The constraint is in place: a new orphan row is rejected.
        with pytest.raises(psycopg.Error) as excinfo:
            conn.execute(
                "INSERT INTO " + q_orders + " (id, customer_id) VALUES (2, 98)"
            )
        err = excinfo.value
        sqlstate = getattr(err, "sqlstate", None)
        foreign_key_violation = getattr(
            getattr(psycopg, "errors", None), "ForeignKeyViolation", None
        )
        assert sqlstate == "23503" or (
            foreign_key_violation is not None
            and isinstance(err, foreign_key_violation)
        ), repr(err)

        # The plan still has the validation left to do.
        code, plan2_out = _run(capfd, project_dir, "plan", "--detailed-exitcode")
        assert code == 2, plan2_out
        assert "VALIDATE CONSTRAINT" in plan2_out, plan2_out

        # Remove the orphan and apply again.
        conn.execute("DELETE FROM " + q_orders + " WHERE id = 1")
        code, apply2_out = _run(capfd, project_dir, "apply")
        assert code == 0, apply2_out
        assert "Converged" in apply2_out, apply2_out
    finally:
        try:
            conn.execute('DROP SCHEMA IF EXISTS "' + schema + '" CASCADE')
        finally:
            conn.close()