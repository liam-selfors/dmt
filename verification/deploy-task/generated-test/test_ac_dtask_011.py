# hotdocs-criterion: sha256:4520b56ca03852ead162ab80ce398731fd7a608339185e1dd6d288d19d2945c6
import json
import os
import uuid

import pytest

import deploy_task


def _dsn():
    for name in ("DMT_TEST_POSTGRES_DSN", "VAR_DMT_TEST_POSTGRES_DSN", "VAR-DMT-TEST-POSTGRES-DSN"):
        value = os.environ.get(name)
        if value:
            return value
    return None


def _write(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(text)


MODEL_YML = (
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


def test_ac_dtask_011_apply_enforces_fk_then_plan_no_changes(tmp_path, capsys):
    dsn = _dsn()
    if not dsn:
        pytest.skip("DMT_TEST_POSTGRES_DSN is not set")
    psycopg = pytest.importorskip("psycopg")

    schema = "dmt_t011_" + uuid.uuid4().hex[:12]
    project = tmp_path / "shop"
    project_dir = str(project)

    _write(os.path.join(project_dir, "dmt_project.yml"), "name: shop\nconfig-version: 1\n")
    _write(
        os.path.join(project_dir, "profiles.yml"),
        "shop:\n"
        "  target: dev\n"
        "  outputs:\n"
        "    dev:\n"
        "      type: postgres\n"
        "      dsn: " + json.dumps(dsn) + "\n"
        "      schema: " + json.dumps(schema) + "\n"
        "      threads: 1\n",
    )
    _write(os.path.join(project_dir, "models", "shop.yml"), MODEL_YML)

    common = ["--project-dir", project_dir, "--profiles-dir", project_dir]

    try:
        rc_apply = deploy_task.main(["apply"] + common)
        captured = capsys.readouterr()
        assert rc_apply == 0, captured.out + captured.err

        with psycopg.connect(dsn, autocommit=True) as conn:
            with pytest.raises(psycopg.Error) as excinfo:
                conn.execute(
                    "INSERT INTO " + schema + ".orders (order_id, customer_id) VALUES (1, 987654321)"
                )
        err = excinfo.value
        assert getattr(err, "sqlstate", None) == "23503" or isinstance(
            err, psycopg.errors.ForeignKeyViolation
        ), repr(err)

        capsys.readouterr()
        deploy_task.main(["plan"] + common)
        out = capsys.readouterr().out
        assert "No changes." in out, out
    finally:
        try:
            with psycopg.connect(dsn, autocommit=True) as conn:
                conn.execute("DROP SCHEMA IF EXISTS " + schema + " CASCADE")
        except Exception:
            pass