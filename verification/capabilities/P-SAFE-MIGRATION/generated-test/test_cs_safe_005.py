# hotdocs-criterion: sha256:c2b40e56e2d2c3a330145634dae9db81491ae646fc886b0f660dd4273ba65544
"""CS-SAFE-005: a held lock makes apply fail fast with a lock timeout.

Given that time_entry project applied to a postgres target whose output
sets lock_timeout: 1, and a second database session that has run "BEGIN"
and then a SELECT from time_entry and keeps its transaction open,
when a nullable column "note" (string) is added to time_entry and
"dmt apply" runs, then it exits 1 within 30 seconds and its output
contains "lock timeout"; after the second session rolls back,
"dmt apply" exits 0.
"""

import json
import os
import threading
import time
import uuid
from pathlib import Path

import pytest

import deploy_task


DSN_VAR = "DMT_TEST_POSTGRES_DSN"


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _model_text(with_note):
    lines = [
        "version: 1",
        "entities:",
        "  - name: time_entry",
        "    columns:",
        "      - name: id",
        "        type: bigint",
        "        primary_key: true",
        "      - name: hours",
        "        type: integer",
    ]
    if with_note:
        lines += [
            "      - name: note",
            "        type: string",
        ]
    lines += [
        "    checks:",
        "      - expression: " + json.dumps("hours > 0 and hours <= 24"),
    ]
    return "\n".join(lines) + "\n"


def _write_project(project_dir, dsn, schema):
    (project_dir / "dmt_project.yml").write_text(
        "name: shop\nconfig-version: 1\n"
    )
    profiles = (
        "shop:\n"
        "  target: dev\n"
        "  outputs:\n"
        "    dev:\n"
        "      type: postgres\n"
        "      dsn: " + json.dumps(dsn) + "\n"
        "      schema: " + json.dumps(schema) + "\n"
        "      lock_timeout: 1\n"
    )
    (project_dir / "profiles.yml").write_text(profiles)
    models = project_dir / "models"
    models.mkdir(exist_ok=True)
    (models / "time_entry.yml").write_text(_model_text(with_note=False))


def _run(verb_args, project_dir):
    argv = list(verb_args) + [
        "--project-dir",
        str(project_dir),
        "--profiles-dir",
        str(project_dir),
    ]
    return deploy_task.main(argv)


def _quote_ident(name):
    return '"' + name.replace('"', '""') + '"'


def test_cs_safe_005_apply_fails_on_lock_timeout_then_succeeds(tmp_path, capfd):
    dsn = os.environ.get(DSN_VAR)
    if not dsn:
        pytest.skip(DSN_VAR + " is not set")
    psycopg = pytest.importorskip("psycopg")

    schema = "dmt_cs_safe_005_" + uuid.uuid4().hex[:12]
    project_dir = tmp_path / "project"
    project_dir.mkdir()
    _write_project(project_dir, dsn, schema)

    blocker = None
    try:
        # Given: the time_entry project applied.
        capfd.readouterr()
        rc_first = _run(["apply"], project_dir)
        out, err = capfd.readouterr()
        assert rc_first == 0, "initial apply failed:\n" + out + err

        # A second session that has run BEGIN and a SELECT, and keeps its
        # transaction open.
        blocker = psycopg.connect(dsn, autocommit=True)
        blocker.execute("BEGIN")
        blocker.execute(
            "SELECT * FROM " + _quote_ident(schema) + "." + _quote_ident("time_entry")
        ).fetchall()

        # When: a nullable column "note" (string) is added and apply runs.
        (project_dir / "models" / "time_entry.yml").write_text(
            _model_text(with_note=True)
        )

        result = {}

        def _apply_in_thread():
            try:
                result["rc"] = _run(["apply"], project_dir)
            except BaseException as exc:  # pragma: no cover - reported below
                result["exc"] = exc

        capfd.readouterr()
        started = time.monotonic()
        worker = threading.Thread(target=_apply_in_thread, daemon=True)
        worker.start()
        worker.join(timeout=30)
        elapsed = time.monotonic() - started
        hung = worker.is_alive()
        if hung:
            # Unblock the apply so the test can finish, then fail.
            blocker.execute("ROLLBACK")
            worker.join(timeout=60)
        out, err = capfd.readouterr()
        output = out + err

        assert not hung, (
            "dmt apply did not finish within 30 seconds while the lock was held:\n"
            + output
        )
        assert "exc" not in result, "dmt apply raised: " + repr(result.get("exc"))
        assert elapsed < 30, "dmt apply took " + repr(elapsed) + " seconds"
        assert result["rc"] == 1, (
            "expected exit 1, got " + repr(result["rc"]) + ":\n" + output
        )
        assert "lock timeout" in output, (
            "output does not mention 'lock timeout':\n" + output
        )

        # After the second session rolls back, apply succeeds.
        blocker.execute("ROLLBACK")
        blocker.close()
        blocker = None

        capfd.readouterr()
        rc_second = _run(["apply"], project_dir)
        out, err = capfd.readouterr()
        assert rc_second == 0, (
            "apply after rollback exited " + repr(rc_second) + ":\n" + out + err
        )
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
            with psycopg.connect(dsn, autocommit=True) as cleanup:
                cleanup.execute(
                    "DROP SCHEMA IF EXISTS " + _quote_ident(schema) + " CASCADE"
                )
        except Exception:
            pass