# hotdocs-criterion: sha256:b299286c289775d18779d3966ee07995a9f27ac27e1148915bf9ba717ab9559b
"""CS-SAFE-007: deferred constraint validation on postgres.

Given a postgres target and a project whose dmt_project.yml sets
defaults constraint_validation: deferred, a foreign key added to an
existing table holding an orphan row is added NOT VALID, the apply
reports "Apply partly complete" (exit 1) while the constraint is in
place, the plan still shows the VALIDATE CONSTRAINT, and after the
orphan is removed a second apply converges.
"""

import json
import os
import uuid

import pytest

import deploy_task


DSN_VAR = "DMT_TEST_POSTGRES_DSN"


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
        "--project-dir", str(project_dir),
        "--profiles-dir", str(project_dir),
    ]
    code = deploy_task.main(argv)
    captured = capfd.readouterr()
    return code, (captured.out or "") + (captured.err or "")


def _is_fk_violation(exc):
    sqlstate = getattr(exc, "sqlstate", None)
    if sqlstate is None:
        diag = getattr(exc, "diag", None)
        sqlstate = getattr(diag, "sqlstate", None) if diag is not None else None
    if sqlstate == "23503":
        return True
    name = type(exc).__name__
    if name == "ForeignKeyViolation":
        return True
    return "foreign key" in str(exc).lower()


def test_cs_safe_007_deferred_foreign_key_validation(tmp_path, capfd):
    dsn = os.environ.get(DSN_VAR)
    if not dsn:
        pytest.skip(DSN_VAR + " is not set")
    psycopg = pytest.importorskip("psycopg")

    schema = "dmt_cs_safe_007_" + uuid.uuid4().hex[:12]
    project_dir = tmp_path / "project"
    (project_dir / "models").mkdir(parents=True)
    _write(project_dir / "dmt_project.yml", _project_yml())
    _write(project_dir / "profiles.yml", _profiles_yml(dsn, schema))
    model_path = project_dir / "models" / "shop.yml"
    _write(model_path, _model_yml(with_reference=False))

    admin = psycopg.connect(dsn, autocommit=True)
    qschema = '"' + schema + '"'
    try:
        # Given: the project without the foreign key, applied.
        code, out = _run(capfd, project_dir, "apply")
        assert code == 0, out

        # Rows: customer (1), orders (1, 99) -- an orphan for the future FK.
        admin.execute("INSERT INTO " + qschema + ".customer (id) VALUES (1)")
        admin.execute(
            "INSERT INTO " + qschema + ".orders (id, customer_id) VALUES (1, 99)"
        )

        # orders.customer_id now references customer.
        _write(model_path, _model_yml(with_reference=True))

        # When: dmt plan
        plan_code, plan_out = _run(capfd, project_dir, "plan")
        assert "NOT VALID" in plan_out, plan_out
        assert "VALIDATE CONSTRAINT" in plan_out, plan_out

        # dmt apply: partial, exit 1
        apply_code, apply_out = _run(capfd, project_dir, "apply")
        assert apply_code == 1, apply_out
        assert "Apply partly complete" in apply_out, apply_out

        # The constraint is in place: inserting (2, 98) fails with an FK violation.
        failure = None
        try:
            admin.execute(
                "INSERT INTO " + qschema + ".orders (id, customer_id) VALUES (2, 98)"
            )
        except Exception as exc:  # noqa: BLE001
            failure = exc
        assert failure is not None, "insert of orphan (2, 98) unexpectedly succeeded"
        assert _is_fk_violation(failure), repr(failure)

        # dmt plan --detailed-exitcode: still has the validation left.
        dplan_code, dplan_out = _run(capfd, project_dir, "plan", "--detailed-exitcode")
        assert dplan_code == 2, dplan_out
        assert "VALIDATE CONSTRAINT" in dplan_out, dplan_out

        # Remove the orphan and apply again.
        admin.execute("DELETE FROM " + qschema + ".orders WHERE id = 1")
        apply2_code, apply2_out = _run(capfd, project_dir, "apply")
        assert apply2_code == 0, apply2_out
        assert "Converged" in apply2_out, apply2_out
    finally:
        try:
            admin.execute("DROP SCHEMA IF EXISTS " + qschema + " CASCADE")
        finally:
            admin.close()