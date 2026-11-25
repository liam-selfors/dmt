# hotdocs-criterion: sha256:b3d5a02a1585c4dfe3eb9e45537f7e19e96e5bd11dd6c65315ce9de63c5cde97
import json
import os
import uuid

import pytest

import deploy_task


def _dsn():
    return os.environ.get("DMT_TEST_POSTGRES_DSN") or os.environ.get("VAR-DMT-TEST-POSTGRES-DSN")


def _write(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(text)


def _drop_schema(psycopg, dsn, schema):
    try:
        with psycopg.connect(dsn, autocommit=True) as conn:
            conn.execute("DROP SCHEMA IF EXISTS " + schema + " CASCADE")
    except Exception:
        pass


def test_apply_then_fk_violation_then_plan_no_changes(tmp_path, capsys):
    dsn = _dsn()
    if not dsn:
        pytest.skip("DMT_TEST_POSTGRES_DSN is not set")
    psycopg = pytest.importorskip("psycopg")

    schema = "dmt_t_" + uuid.uuid4().hex[:12]

    project_dir = tmp_path / "shop"
    profiles_dir = tmp_path / "profiles"
    project_dir.mkdir()
    profiles_dir.mkdir()

    _write(str(project_dir / "dmt_project.yml"), "name: shop\nconfig-version: 1\n")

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
    _write(str(profiles_dir / "profiles.yml"), profiles)

    model = (
        "version: 1\n"
        "entities:\n"
        "  - name: customer\n"
        "    columns:\n"
        "      - name: customer_id\n"
        "        type: bigint\n"
        "        primary_key: true\n"
        "  - name: orders\n"
        "    columns:\n"
        "      - name: order_id\n"
        "        type: bigint\n"
        "        primary_key: true\n"
        "      - name: customer_id\n"
        "        type: bigint\n"
        "        references: ref('customer')\n"
    )
    _write(str(project_dir / "models" / "shop.yml"), model)

    common = [
        "--project-dir", str(project_dir),
        "--profiles-dir", str(profiles_dir),
    ]

    try:
        rc_apply = deploy_task.main(["apply"] + common)
        apply_out = capsys.readouterr()
        assert rc_apply == 0, apply_out.out + apply_out.err

        fk_violation = False
        with psycopg.connect(dsn, autocommit=True) as conn:
            try:
                conn.execute(
                    "INSERT INTO " + schema + ".orders (order_id, customer_id) VALUES (1, 999999)"
                )
            except psycopg.errors.ForeignKeyViolation:
                fk_violation = True
        assert fk_violation, "insert of an orders row with an unknown customer_id did not fail with a foreign key violation"

        rc_plan = deploy_task.main(["plan"] + common)
        plan_out = capsys.readouterr()
        assert rc_plan == 0, plan_out.out + plan_out.err
        assert "No changes." in plan_out.out, plan_out.out
    finally:
        _drop_schema(psycopg, dsn, schema)