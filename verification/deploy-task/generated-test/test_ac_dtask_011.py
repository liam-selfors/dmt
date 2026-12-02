# hotdocs-criterion: sha256:8a2b19752512864f3673f764903e5d7769071ea60dc43dabc042b5fbd6e3eb50
"""AC-DTASK-011: after apply, the postgres foreign key is enforced natively and
a fresh plan reports "No changes."."""

import json
import os
import uuid

import pytest

import deploy_task


DSN_ENV = "DMT_TEST_POSTGRES_DSN"


def _write(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


@pytest.fixture
def pg_dsn():
    dsn = os.environ.get(DSN_ENV)
    if not dsn:
        pytest.skip(DSN_ENV + " is not set")
    return dsn


def test_apply_then_fk_violation_then_plan_no_changes(tmp_path, pg_dsn, monkeypatch, capsys):
    psycopg = pytest.importorskip("psycopg")

    monkeypatch.delenv("DMT_TARGET", raising=False)
    monkeypatch.delenv("DMT_PROFILES_DIR", raising=False)

    schema = "dmt_ac011_" + uuid.uuid4().hex[:12]

    project_dir = tmp_path / "shop"
    profiles_dir = tmp_path / "profiles"

    # Minimal project: exactly the two lines.
    _write(project_dir / "dmt_project.yml", "name: shop\nconfig-version: 1\n")

    profiles = (
        "shop:\n"
        "  target: dev\n"
        "  outputs:\n"
        "    dev:\n"
        "      type: postgres\n"
        "      dsn: " + json.dumps(pg_dsn) + "\n"
        "      schema: " + json.dumps(schema) + "\n"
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
        "  - name: orders\n"
        "    columns:\n"
        "      - name: order_id\n"
        "        type: bigint\n"
        "        primary_key: true\n"
        "      - name: customer_id\n"
        "        type: bigint\n"
        "        references: ref('customer')\n"
    )
    _write(project_dir / "models" / "shop.yml", model)

    common = [
        "--project-dir", str(project_dir),
        "--profiles-dir", str(profiles_dir),
        "--target", "dev",
    ]

    try:
        rc_apply = deploy_task.main(["apply"] + common)
        apply_out = capsys.readouterr()
        assert rc_apply == 0, (
            "apply returned " + repr(rc_apply)
            + "\nstdout:\n" + apply_out.out + "\nstderr:\n" + apply_out.err
        )

        fk_violation = False
        error_text = ""
        with psycopg.connect(pg_dsn, autocommit=True) as conn:
            try:
                conn.execute(
                    "INSERT INTO " + schema + ".orders (order_id, customer_id) VALUES (1, 987654321)"
                )
            except psycopg.errors.ForeignKeyViolation as exc:
                fk_violation = True
                error_text = str(exc)
            except psycopg.Error as exc:
                error_text = type(exc).__name__ + ": " + str(exc)
        assert fk_violation, "expected a foreign key violation, got: " + repr(error_text)

        rc_plan = deploy_task.main(["plan"] + common)
        plan_out = capsys.readouterr()
        assert rc_plan == 0, (
            "plan returned " + repr(rc_plan)
            + "\nstdout:\n" + plan_out.out + "\nstderr:\n" + plan_out.err
        )
        assert "No changes." in plan_out.out, (
            "plan output:\n" + plan_out.out + "\nstderr:\n" + plan_out.err
        )
    finally:
        try:
            with psycopg.connect(pg_dsn, autocommit=True) as conn:
                conn.execute("DROP SCHEMA IF EXISTS " + schema + " CASCADE")
        except Exception:
            pass