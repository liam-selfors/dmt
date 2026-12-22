# hotdocs-criterion: sha256:f954df0a1d4ebae0f28725abed97fab17361c1f02ecdb3dfbefff6037d22832e
import json
import os
import uuid

import pytest

import deploy_task


DSN_VAR = "DMT_TEST_POSTGRES_DSN"


def _write(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(text)


def _write_project(project_dir, dsn, schema):
    _write(
        os.path.join(project_dir, "dmt_project.yml"),
        "name: shop\n"
        + "config-version: 1\n"
        + "defaults: {constraint_validation: deferred}\n",
    )
    _write(
        os.path.join(project_dir, "profiles.yml"),
        "shop:\n"
        + "  target: dev\n"
        + "  outputs:\n"
        + "    dev:\n"
        + "      type: postgres\n"
        + "      dsn: " + json.dumps(dsn) + "\n"
        + "      schema: " + json.dumps(schema) + "\n",
    )


def _write_model(project_dir, with_reference):
    customer_id_col = "      - name: customer_id\n" + "        type: bigint\n"
    if with_reference:
        customer_id_col += "        references: \"ref('customer')\"\n"
    _write(
        os.path.join(project_dir, "models", "shop.yml"),
        "version: 1\n"
        + "entities:\n"
        + "  - name: customer\n"
        + "    columns:\n"
        + "      - name: id\n"
        + "        type: bigint\n"
        + "        primary_key: true\n"
        + "  - name: orders\n"
        + "    columns:\n"
        + "      - name: id\n"
        + "        type: bigint\n"
        + "        primary_key: true\n"
        + customer_id_col,
    )


def _run(capfd, project_dir, *args):
    capfd.readouterr()
    argv = list(args) + ["--project-dir", project_dir, "--profiles-dir", project_dir]
    code = deploy_task.main(argv)
    captured = capfd.readouterr()
    return code, captured.out + captured.err


def _qi(name):
    return '"' + name.replace('"', '""') + '"'


def test_cs_safe_007_deferred_foreign_key_validation(tmp_path, capfd):
    dsn = os.environ.get(DSN_VAR)
    if not dsn:
        pytest.skip(DSN_VAR + " is not set")
    psycopg = pytest.importorskip("psycopg")

    schema = "dmt_cs_safe_007_" + uuid.uuid4().hex[:12]
    project_dir = str(tmp_path / "project")
    os.makedirs(project_dir, exist_ok=True)
    _write_project(project_dir, dsn, schema)
    _write_model(project_dir, with_reference=False)

    conn = psycopg.connect(dsn, autocommit=True)
    try:
        # Given: the project applied
        code, out = _run(capfd, project_dir, "apply")
        assert code == 0, out

        customer = _qi(schema) + "." + _qi("customer")
        orders = _qi(schema) + "." + _qi("orders")
        conn.execute("INSERT INTO " + customer + " (id) VALUES (1)")
        conn.execute("INSERT INTO " + orders + " (id, customer_id) VALUES (1, 99)")

        _write_model(project_dir, with_reference=True)

        # When: dmt plan
        plan_code, plan_out = _run(capfd, project_dir, "plan")
        assert "NOT VALID" in plan_out, plan_out
        assert "VALIDATE CONSTRAINT" in plan_out, plan_out

        # then dmt apply
        apply_code, apply_out = _run(capfd, project_dir, "apply")
        assert apply_code == 1, apply_out
        assert "Apply partly complete" in apply_out, apply_out

        # then inserting (2, 98) is tried: fails with a foreign key violation
        fk_error = None
        try:
            conn.execute("INSERT INTO " + orders + " (id, customer_id) VALUES (2, 98)")
        except psycopg.Error as exc:
            fk_error = exc
        assert fk_error is not None, "insert of (2, 98) succeeded although the foreign key is in place"
        sqlstate = getattr(fk_error, "sqlstate", None)
        if sqlstate is None and getattr(fk_error, "diag", None) is not None:
            sqlstate = fk_error.diag.sqlstate
        assert sqlstate == "23503" or "foreign key" in str(fk_error).lower(), str(fk_error)

        # then dmt plan --detailed-exitcode
        plan2_code, plan2_out = _run(capfd, project_dir, "plan", "--detailed-exitcode")
        assert plan2_code == 2, plan2_out
        assert "VALIDATE CONSTRAINT" in plan2_out, plan2_out

        # then the orders row (1, 99) is deleted and dmt apply runs again
        conn.execute("DELETE FROM " + orders + " WHERE id = 1")
        apply2_code, apply2_out = _run(capfd, project_dir, "apply")
        assert apply2_code == 0, apply2_out
        assert "Converged" in apply2_out, apply2_out
    finally:
        try:
            conn.execute("DROP SCHEMA IF EXISTS " + _qi(schema) + " CASCADE")
        finally:
            conn.close()