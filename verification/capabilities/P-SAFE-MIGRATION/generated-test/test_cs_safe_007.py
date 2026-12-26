# hotdocs-criterion: sha256:21c4eec035424ef27d41879cac30699ff3acb4673dfc5770f2129121da292bbc
"""CS-SAFE-007: a foreign key added NOT VALID under constraint_validation: deferred
is in place even when its validation fails, and validates once the bad row is gone."""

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
        "--project-dir", project_dir, "--profiles-dir", project_dir,
    ]
    code = deploy_task.main(argv)
    captured = capfd.readouterr()
    return code, (captured.out or "") + (captured.err or "")


def _qi(name):
    return '"' + name.replace('"', '""') + '"'


def test_cs_safe_007_deferred_foreign_key_validation(tmp_path, capfd):
    dsn = os.environ.get(DSN_VAR)
    if not dsn:
        pytest.skip(DSN_VAR + " is not set")
    psycopg = pytest.importorskip("psycopg")

    schema = "dmt_cs_safe_007_" + uuid.uuid4().hex[:12]
    project_dir = str(tmp_path)
    os.makedirs(os.path.join(project_dir, "models"), exist_ok=True)
    _write(os.path.join(project_dir, "dmt_project.yml"), _project_yml())
    _write(os.path.join(project_dir, "profiles.yml"), _profiles_yml(dsn, schema))
    model_path = os.path.join(project_dir, "models", "shop.yml")
    _write(model_path, _model_yml(with_reference=False))

    conn = psycopg.connect(dsn, autocommit=True)
    try:
        customer = _qi(schema) + "." + _qi("customer")
        orders = _qi(schema) + "." + _qi("orders")

        # Given: the project without the reference, applied.
        code, out = _run(capfd, project_dir, "apply")
        assert code == 0, out

        conn.execute("INSERT INTO " + customer + " (id) VALUES (1)")
        conn.execute("INSERT INTO " + orders + " (id, customer_id) VALUES (1, 99)")

        _write(model_path, _model_yml(with_reference=True))

        # When: dmt plan
        code, plan_out = _run(capfd, project_dir, "plan")
        assert "NOT VALID" in plan_out, plan_out
        assert "VALIDATE CONSTRAINT" in plan_out, plan_out

        # then dmt apply
        code, apply_out = _run(capfd, project_dir, "apply")
        assert code == 1, apply_out
        assert "Apply partly complete" in apply_out, apply_out

        # then inserting the orphan (2, 98) fails: the constraint is in place
        with pytest.raises(psycopg.Error) as excinfo:
            conn.execute(
                "INSERT INTO " + orders + " (id, customer_id) VALUES (2, 98)"
            )
        err = excinfo.value
        sqlstate = getattr(err, "sqlstate", None)
        fk_cls = getattr(getattr(psycopg, "errors", None), "ForeignKeyViolation", None)
        assert sqlstate == "23503" or (
            fk_cls is not None and isinstance(err, fk_cls)
        ), repr(err)

        # then dmt plan --detailed-exitcode
        code, plan2_out = _run(capfd, project_dir, "plan", "--detailed-exitcode")
        assert code == 2, plan2_out
        assert "VALIDATE CONSTRAINT" in plan2_out, plan2_out

        # then the orphan (1, 99) is deleted and dmt apply runs again
        conn.execute("DELETE FROM " + orders + " WHERE id = 1")
        code, apply2_out = _run(capfd, project_dir, "apply")
        assert code == 0, apply2_out
        assert "Converged" in apply2_out, apply2_out
    finally:
        try:
            conn.execute("DROP SCHEMA IF EXISTS " + _qi(schema) + " CASCADE")
        finally:
            conn.close()