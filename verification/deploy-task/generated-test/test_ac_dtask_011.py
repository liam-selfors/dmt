# hotdocs-criterion: sha256:68951e544436a7972c3cba2fad6f9faec75fa62030bda378335a7239f5ffe2b1
"""AC-DTASK-011: after apply on postgres, a native foreign key rejects an
orphan row, and a second plan reports no changes (R-DTASK-004)."""

import json
import os
import uuid

import pytest

import deploy_task


DSN_ENV = "DMT_TEST_POSTGRES_DSN"


def _write(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(text)


def _build_project(root, dsn, schema):
    project_dir = os.path.join(root, "shop")
    _write(
        os.path.join(project_dir, "dmt_project.yml"),
        "name: shop\n" + "config-version: 1\n",
    )
    profiles = (
        "shop:\n"
        + "  target: dev\n"
        + "  outputs:\n"
        + "    dev:\n"
        + "      type: postgres\n"
        + "      dsn: " + json.dumps(dsn) + "\n"
        + "      schema: " + json.dumps(schema) + "\n"
        + "      threads: 1\n"
    )
    _write(os.path.join(project_dir, "profiles.yml"), profiles)
    model = (
        "version: 1\n"
        + "entities:\n"
        + "  - name: customer\n"
        + "    columns:\n"
        + "      - name: customer_id\n"
        + "        type: integer\n"
        + "        primary_key: true\n"
        + "  - name: orders\n"
        + "    columns:\n"
        + "      - name: order_id\n"
        + "        type: integer\n"
        + "        primary_key: true\n"
        + "      - name: customer_id\n"
        + "        type: integer\n"
        + "        references: \"ref('customer')\"\n"
    )
    _write(os.path.join(project_dir, "models", "shop.yml"), model)
    return project_dir


def _drop_schema(psycopg, dsn, schema):
    try:
        with psycopg.connect(dsn, autocommit=True) as conn:
            conn.execute('DROP SCHEMA IF EXISTS "' + schema + '" CASCADE')
    except Exception:
        pass


def test_ac_dtask_011_native_fk_rejects_orphan_and_plan_converges(
    tmp_path, capsys, monkeypatch
):
    dsn = os.environ.get(DSN_ENV)
    if not dsn:
        pytest.skip(DSN_ENV + " is not set")
    psycopg = pytest.importorskip("psycopg")

    monkeypatch.delenv("DMT_TARGET", raising=False)
    monkeypatch.delenv("DMT_PROFILES_DIR", raising=False)

    schema = "dmt_ac011_" + uuid.uuid4().hex[:12]
    project_dir = _build_project(str(tmp_path), dsn, schema)
    common = [
        "--project-dir", project_dir,
        "--profiles-dir", project_dir,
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
            conn.execute(
                'INSERT INTO "' + schema + '".customer (customer_id) VALUES (1)'
            )
            with pytest.raises(psycopg.errors.ForeignKeyViolation):
                conn.execute(
                    'INSERT INTO "' + schema + '".orders (order_id, customer_id) '
                    + "VALUES (1, 987654)"
                )

        capsys.readouterr()
        rc_plan = deploy_task.main(["plan"] + common)
        plan_out = capsys.readouterr()
        assert rc_plan == 0, (
            "plan returned " + repr(rc_plan)
            + "\nstdout:\n" + plan_out.out + "\nstderr:\n" + plan_out.err
        )
        assert "No changes." in plan_out.out, (
            "plan stdout:\n" + plan_out.out + "\nstderr:\n" + plan_out.err
        )
    finally:
        _drop_schema(psycopg, dsn, schema)