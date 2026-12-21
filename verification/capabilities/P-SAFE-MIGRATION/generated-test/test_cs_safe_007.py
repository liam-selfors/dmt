# hotdocs-criterion: sha256:dc584219e8506276846d3279b9b9397bb71ec432b710eb01e6c98da13d64d6cd
import json
import os
import uuid
from pathlib import Path

import pytest

import deploy_task


DSN_VAR = "DMT_TEST_POSTGRES_DSN"


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _write(path, text):
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    Path(path).write_text(text, encoding="utf-8")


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
        text = text + "        references: \"ref('customer')\"\n"
    return text


def _run(capfd, project_dir, verb_args):
    capfd.readouterr()
    argv = list(verb_args) + [
        "--project-dir", str(project_dir),
        "--profiles-dir", str(project_dir),
    ]
    code = deploy_task.main(argv)
    captured = capfd.readouterr()
    return code, (captured.out or "") + (captured.err or "")


def _execute(dsn, sql, params=None):
    import psycopg

    with psycopg.connect(dsn, autocommit=True) as conn:
        with conn.cursor() as cur:
            cur.execute(sql, params)


def test_cs_safe_007_deferred_foreign_key_validation(tmp_path, capfd):
    dsn = os.environ.get(DSN_VAR)
    if not dsn:
        pytest.skip(DSN_VAR + " is not set")
    psycopg = pytest.importorskip("psycopg")

    schema = "dmt_cs_safe_007_" + uuid.uuid4().hex[:12]
    project = tmp_path / "project"
    project.mkdir()
    _write(project / "dmt_project.yml", _project_yml())
    _write(project / "profiles.yml", _profiles_yml(dsn, schema))
    _write(project / "models" / "shop.yml", _model_yml(False))

    q_customer = '"' + schema + '"."customer"'
    q_orders = '"' + schema + '"."orders"'

    try:
        # Given: the project applied
        code, out = _run(capfd, project, ["apply"])
        assert code == 0, out

        # rows inserted: customer (1), orders (1, 99)
        _execute(dsn, "INSERT INTO " + q_customer + " (id) VALUES (1)")
        _execute(dsn, "INSERT INTO " + q_orders + " (id, customer_id) VALUES (1, 99)")

        # orders.customer_id given references: "ref('customer')"
        _write(project / "models" / "shop.yml", _model_yml(True))

        # When: dmt plan
        plan_code, plan_out = _run(capfd, project, ["plan"])
        assert "NOT VALID" in plan_out, plan_out
        assert "VALIDATE CONSTRAINT" in plan_out, plan_out

        # then dmt apply
        apply1_code, apply1_out = _run(capfd, project, ["apply"])
        assert apply1_code == 1, apply1_out
        assert "Apply partly complete" in apply1_out, apply1_out

        # then inserting (2, 98) is tried: fails with a foreign key violation
        with pytest.raises(psycopg.Error) as excinfo:
            _execute(dsn, "INSERT INTO " + q_orders + " (id, customer_id) VALUES (2, 98)")
        err = excinfo.value
        sqlstate = getattr(err, "sqlstate", None)
        if sqlstate is None:
            diag = getattr(err, "diag", None)
            sqlstate = getattr(diag, "sqlstate", None) if diag is not None else None
        assert sqlstate == "23503" or isinstance(
            err, psycopg.errors.ForeignKeyViolation
        ), repr(err)

        # then dmt plan --detailed-exitcode
        plan2_code, plan2_out = _run(capfd, project, ["plan", "--detailed-exitcode"])
        assert plan2_code == 2, plan2_out
        assert "VALIDATE CONSTRAINT" in plan2_out, plan2_out

        # then the orphan row is deleted and dmt apply runs again
        _execute(dsn, "DELETE FROM " + q_orders + " WHERE id = 1 AND customer_id = 99")
        apply2_code, apply2_out = _run(capfd, project, ["apply"])
        assert apply2_code == 0, apply2_out
        assert "Converged" in apply2_out, apply2_out
    finally:
        try:
            _execute(dsn, 'DROP SCHEMA IF EXISTS "' + schema + '" CASCADE')
        except Exception:
            pass