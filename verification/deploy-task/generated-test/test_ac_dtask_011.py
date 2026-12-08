# hotdocs-criterion: sha256:76c79b6b444cd145c1936f4a3e8d3e0b9b3cb93a1190dbea8ed8ac952063580e
"""AC-DTASK-011: after apply on postgres, the foreign key is enforced natively
and a second plan reports no changes."""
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
    _write(
        os.path.join(root, "dmt_project.yml"),
        "name: shop\n" + "config-version: 1\n",
    )
    _write(
        os.path.join(root, "profiles.yml"),
        "shop:\n"
        + "  target: dev\n"
        + "  outputs:\n"
        + "    dev:\n"
        + "      type: postgres\n"
        + "      dsn: " + json.dumps(dsn) + "\n"
        + "      schema: " + json.dumps(schema) + "\n",
    )
    _write(
        os.path.join(root, "models", "shop.yml"),
        "version: 1\n"
        + "entities:\n"
        + "  - name: customer\n"
        + "    columns:\n"
        + "      - name: customer_id\n"
        + "        type: bigint\n"
        + "        primary_key: true\n"
        + "      - name: name\n"
        + "        type: string(100)\n"
        + "  - name: orders\n"
        + "    columns:\n"
        + "      - name: order_id\n"
        + "        type: bigint\n"
        + "        primary_key: true\n"
        + "      - name: customer_id\n"
        + "        type: bigint\n"
        + "        nullable: false\n"
        + "        references: ref('customer')\n",
    )


def test_ac_dtask_011_apply_then_fk_enforced_and_plan_no_changes(tmp_path, monkeypatch, capsys):
    dsn = os.environ.get(DSN_ENV)
    if not dsn:
        pytest.skip(DSN_ENV + " is not set")
    psycopg = pytest.importorskip("psycopg")

    monkeypatch.delenv("DMT_TARGET", raising=False)
    monkeypatch.delenv("DMT_PROFILES_DIR", raising=False)
    monkeypatch.chdir(tmp_path)

    schema = "dmt_t_" + uuid.uuid4().hex[:12]
    project_dir = str(tmp_path / "shop")
    _build_project(project_dir, dsn, schema)

    common = ["--project-dir", project_dir, "--profiles-dir", project_dir, "--target", "dev"]

    try:
        rc_apply = deploy_task.main(["apply"] + common)
        apply_out = capsys.readouterr()
        assert rc_apply == 0, apply_out.out + apply_out.err

        with psycopg.connect(dsn, autocommit=True) as conn:
            with pytest.raises(psycopg.errors.ForeignKeyViolation):
                conn.execute(
                    "INSERT INTO " + schema + ".orders (order_id, customer_id) VALUES (1, 987654321)"
                )

        rc_plan = deploy_task.main(["plan"] + common)
        plan_out = capsys.readouterr()
        assert "No changes." in plan_out.out, plan_out.out + plan_out.err
        assert rc_plan == 0, plan_out.out + plan_out.err
    finally:
        try:
            with psycopg.connect(dsn, autocommit=True) as conn:
                conn.execute("DROP SCHEMA IF EXISTS " + schema + " CASCADE")
        except Exception:
            pass