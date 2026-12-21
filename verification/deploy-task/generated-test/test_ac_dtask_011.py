# hotdocs-criterion: sha256:1b37bca168a3951e3a2000253f77785ce95c6621de217b87ffca840a015c65d1
"""AC-DTASK-011: after apply, an orphan orders row is rejected by the native
foreign key, and a fresh plan reports "No changes." (covers R-DTASK-004)."""

import json
import os
import uuid

import pytest

import deploy_task


DSN_ENV = "DMT_TEST_POSTGRES_DSN"


def _dsn():
    dsn = os.environ.get(DSN_ENV)
    if not dsn:
        pytest.skip(DSN_ENV + " is not set")
    return dsn


def _write(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def _build_project(tmp_path, dsn, schema):
    project_dir = tmp_path / "shop"
    project_dir.mkdir()
    _write(project_dir / "dmt_project.yml", "name: shop\nconfig-version: 1\n")

    profiles_dir = tmp_path / "profiles"
    profiles_dir.mkdir()
    profiles = (
        "shop:\n"
        "  target: dev\n"
        "  outputs:\n"
        "    dev:\n"
        "      type: postgres\n"
        "      dsn: " + json.dumps(dsn) + "\n"
        "      schema: " + json.dumps(schema) + "\n"
        "      threads: 1\n"
    )
    _write(profiles_dir / "profiles.yml", profiles)

    model = (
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
        "        references: ref('customer')\n"
    )
    _write(project_dir / "models" / "shop.yml", model)
    return project_dir, profiles_dir


def test_ac_dtask_011_apply_then_fk_rejects_orphan_and_plan_has_no_changes(
    tmp_path, capsys, monkeypatch
):
    dsn = _dsn()
    psycopg = pytest.importorskip("psycopg")

    monkeypatch.delenv("DMT_TARGET", raising=False)
    monkeypatch.delenv("DMT_PROFILES_DIR", raising=False)

    schema = "dmt_ac011_" + uuid.uuid4().hex[:12]
    project_dir, profiles_dir = _build_project(tmp_path, dsn, schema)
    common = ["--project-dir", str(project_dir), "--profiles-dir", str(profiles_dir)]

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
                    "INSERT INTO " + schema + ".orders (order_id, customer_id) "
                    "VALUES (1, 999999)"
                )

        rc_plan = deploy_task.main(["plan"] + common)
        plan_out = capsys.readouterr()
        assert "No changes." in plan_out.out, (
            "plan returned " + repr(rc_plan)
            + "\nstdout:\n" + plan_out.out + "\nstderr:\n" + plan_out.err
        )
    finally:
        try:
            with psycopg.connect(dsn, autocommit=True) as conn:
                conn.execute("DROP SCHEMA IF EXISTS " + schema + " CASCADE")
        except Exception:
            pass