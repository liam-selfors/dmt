# hotdocs-criterion: sha256:ac4113249d1f888fb9bed216f1ff7ea2571ebba434e93e29d2bdfaa537163466
import json
import os
import threading
import time
import uuid

import pytest

import deploy_task


DSN_VAR = "DMT_TEST_POSTGRES_DSN"


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


MODEL_BASE = (
    "version: 1\n"
    "entities:\n"
    "  - name: time_entry\n"
    "    columns:\n"
    "      - {name: id, type: bigint, primary_key: true}\n"
    "      - {name: hours, type: integer}\n"
)

MODEL_WITH_NOTE = MODEL_BASE + "      - {name: note, type: string}\n"

CHECKS = (
    "    checks:\n"
    "      - {expression: \"hours > 0 and hours <= 24\"}\n"
)


def write_project(project_dir, dsn, schema, with_note):
    os.makedirs(os.path.join(project_dir, "models"), exist_ok=True)
    with open(os.path.join(project_dir, "dmt_project.yml"), "w") as f:
        f.write("name: shop\n" + "config-version: 1\n")
    with open(os.path.join(project_dir, "profiles.yml"), "w") as f:
        f.write(
            "shop:\n"
            + "  target: dev\n"
            + "  outputs:\n"
            + "    dev:\n"
            + "      type: postgres\n"
            + "      dsn: " + json.dumps(dsn) + "\n"
            + "      schema: " + json.dumps(schema) + "\n"
            + "      lock_timeout: 1\n"
        )
    model = (MODEL_WITH_NOTE if with_note else MODEL_BASE) + CHECKS
    with open(os.path.join(project_dir, "models", "time_entry.yml"), "w") as f:
        f.write(model)


def run_dmt(capsys, project_dir, *args):
    capsys.readouterr()
    code = deploy_task.main(
        [args[0], *args[1:], "--project-dir", project_dir, "--profiles-dir", project_dir]
    )
    out = capsys.readouterr()
    return code, out.out + out.err


def test_cs_safe_005_lock_timeout_then_apply_after_rollback(tmp_path, capsys):
    dsn = os.environ.get(DSN_VAR)
    if not dsn:
        pytest.skip(DSN_VAR + " is not set")
    psycopg = pytest.importorskip("psycopg")

    schema = "dmt_cs005_" + uuid.uuid4().hex[:12]
    project_dir = str(tmp_path.resolve())
    write_project(project_dir, dsn, schema, with_note=False)

    blocker = None
    try:
        code, output = run_dmt(capsys, project_dir, "apply")
        assert code == 0, output

        blocker = psycopg.connect(dsn, autocommit=True)
        blocker.execute("BEGIN")
        blocker.execute('SELECT * FROM "' + schema + '".time_entry').fetchall()

        write_project(project_dir, dsn, schema, with_note=True)

        result = {}

        def target():
            try:
                result["code"] = deploy_task.main(
                    ["apply", "--project-dir", project_dir, "--profiles-dir", project_dir]
                )
            except BaseException as exc:  # noqa: BLE001
                result["exc"] = exc

        capsys.readouterr()
        started = time.monotonic()
        thread = threading.Thread(target=target, daemon=True)
        thread.start()
        thread.join(timeout=60)
        elapsed = time.monotonic() - started
        if thread.is_alive():
            blocker.execute("ROLLBACK")
            thread.join(timeout=30)
            pytest.fail("dmt apply did not finish within 60 seconds while the lock was held")
        captured = capsys.readouterr()
        output = captured.out + captured.err

        assert "exc" not in result, repr(result.get("exc"))
        assert result["code"] == 1, output
        assert elapsed < 30, "apply took " + repr(elapsed) + " seconds"
        assert "lock timeout" in output.lower(), output

        blocker.execute("ROLLBACK")

        code, output = run_dmt(capsys, project_dir, "apply")
        assert code == 0, output
    finally:
        if blocker is not None:
            try:
                blocker.execute("ROLLBACK")
            except Exception:
                pass
            try:
                blocker.close()
            except Exception:
                pass
        try:
            with psycopg.connect(dsn, autocommit=True) as conn:
                conn.execute('DROP SCHEMA IF EXISTS "' + schema + '" CASCADE')
        except Exception:
            pass