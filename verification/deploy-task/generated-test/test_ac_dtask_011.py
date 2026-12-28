# hotdocs-criterion: sha256:a40be771bfc6b1358fd16ac2cb439c58a3ebafe44962bef0dd9d1ce21b302ae4
"""AC-DTASK-011: after apply on postgres, the foreign key is enforced natively
and a second plan prints "No changes." (R-DTASK-004)."""

import json
import os
import uuid

import pytest

import deploy_task


DSN_ENV = "DMT_TEST_POSTGRES_DSN"


def _dsn():
    value = os.environ.get(DSN_ENV)
    if not value:
        pytest.skip(DSN_ENV + " is not set")
    return value


def _write(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def _build_project(root, dsn, schema):
    project = root / "shop"
    project.mkdir()
    _write(project / "dmt_project.yml", "name: shop\nconfig-version: 1\n")
    _write(
        project / "profiles.yml",
        "shop:\n"
        "  target: dev\n"
        "  outputs:\n"
        "    dev:\n"
        "      type: postgres\n"
        "      dsn: " + json.dumps(dsn) + "\n"
        "      schema: " + json.dumps(schema) + "\n"
        "      threads: 1\n",
    )
    _write(
        project / "models" / "shop.yml",
        "version: 1\n"
        "entities:\n"
        "  - name: customer\n"
        "    columns:\n"
        "      - name: customer_id\n"
        "        type: bigint\n"
        "        primary_key: true\n"
        "      - name: name\n"
        "        type: string(100)\n"
        "  - name: orders\n"
        "    columns:\n"
        "      - name: order_id\n"
        "        type: bigint\n"
        "        primary_key: true\n"
        "      - name: customer_id\n"
        "        type: bigint\n"
        "        nullable: false\n"
        "        references: ref('customer')\n",
    )
    return project


def _drop_schema(psycopg, dsn, schema):
    try:
        with psycopg.connect(dsn, autocommit=True) as conn:
            conn.execute('DROP SCHEMA IF EXISTS "' + schema + '" CASCADE')
    except Exception:
        pass


def test_apply_then_fk_violation_then_plan_no_changes(tmp_path, capsys, monkeypatch):
    dsn = _dsn()
    psycopg = pytest.importorskip("psycopg")

    monkeypatch.delenv("DMT_TARGET", raising=False)
    monkeypatch.delenv("DMT_PROFILES_DIR", raising=False)

    schema = "dmt_t_" + uuid.uuid4().hex[:12]
    project = _build_project(tmp_path, dsn, schema)
    common = [
        "--project-dir", str(project),
        "--profiles-dir", str(project),
        "--target", "dev",
    ]

    try:
        rc_apply = deploy_task.main(["apply"] + common)
        apply_out = capsys.readouterr()
        assert rc_apply == 0, (
            "apply returned " + repr(rc_apply)
            + "\nstdout:\n" + apply_out.out + "\nstderr:\n" + apply_out.err
        )

        with psycopg.connect(dsn, autocommit=True) as conn:
            with pytest.raises(psycopg.errors.ForeignKeyViolation):
                conn.execute(
                    'INSERT INTO "' + schema + '".orders (order_id, customer_id) '
                    "VALUES (%s, %s)",
                    (1, 999999),
                )

        rc_plan = deploy_task.main(["plan"] + common)
        plan_out = capsys.readouterr()
        assert rc_plan == 0, (
            "plan returned " + repr(rc_plan)
            + "\nstdout:\n" + plan_out.out + "\nstderr:\n" + plan_out.err
        )
        assert "No changes." in plan_out.out, plan_out.out
        assert "to add" not in plan_out.out, plan_out.out
    finally:
        _drop_schema(psycopg, dsn, schema)