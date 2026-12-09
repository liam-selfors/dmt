# hotdocs-criterion: sha256:2f5ce715d6d1b843670b14cf3ca65302e09c093ecfa8f70f745384ad67df3578
"""CS-SAFE-005: a held lock makes "dmt apply" fail fast with a lock timeout,
and the same apply succeeds once the blocking session rolls back.

Covers: P-SAFE-MIGRATION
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


def _model_text(with_note):
    text = (
        "version: 1\n"
        "entities:\n"
        "  - name: time_entry\n"
        "    checks:\n"
        "      - {expression: \"hours > 0 and hours <= 24\"}\n"
        "    columns:\n"
        "      - {name: id, type: bigint, primary_key: true}\n"
        "      - {name: hours, type: integer}\n"
    )
    if with_note:
        text = text + "      - {name: note, type: string}\n"
    return text


def _write_project(project_dir, dsn, schema):
    (project_dir / "dmt_project.yml").write_text(
        "name: shop\nconfig-version: 1\n", encoding="utf-8"
    )
    (project_dir / "profiles.yml").write_text(
        "shop:\n"
        "  target: dev\n"
        "  outputs:\n"
        "    dev:\n"
        "      type: postgres\n"
        "      dsn: " + json.dumps(dsn) + "\n"
        "      schema: " + json.dumps(schema) + "\n"
        "      lock_timeout: 1\n",
        encoding="utf-8",
    )
    models = project_dir / "models"
    models.mkdir(exist_ok=True)
    (models / "time_entry.yml").write_text(_model_text(False), encoding="utf-8")


def _argv(verb, project_dir, *extra):
    return [verb] + list(extra) + [
        "--project-dir",
        str(project_dir),
        "--profiles-dir",
        str(project_dir),
    ]


def _run(capfd, argv):
    capfd.readouterr()
    rc = deploy_task.main(argv)
    out, err = capfd.readouterr()
    return rc, out + err


def test_cs_safe_005_apply_fails_on_lock_timeout_then_succeeds(tmp_path, capfd):
    dsn = os.environ.get(DSN_VAR)
    if not dsn:
        pytest.skip(DSN_VAR + " is not set")
    psycopg = pytest.importorskip("psycopg")

    schema = "dmt_cs_safe_005_" + uuid.uuid4().hex[:10]
    project_dir = tmp_path / "project"
    project_dir.mkdir()
    _write_project(project_dir, dsn, schema)

    session2 = None
    try:
        # Given: the project applied to the postgres target.
        rc, output = _run(capfd, _argv("apply", project_dir))
        assert rc == 0, "initial apply failed:\n" + output

        # A second session opens a transaction that reads time_entry and
        # keeps it open, holding an ACCESS SHARE lock on the table.
        session2 = psycopg.connect(dsn, autocommit=True)
        session2.execute("BEGIN")
        session2.execute(
            'SELECT * FROM "' + schema + '"."time_entry"'
        ).fetchall()

        # When: a nullable column "note" is added and "dmt apply" runs.
        (project_dir / "models" / "time_entry.yml").write_text(
            _model_text(True), encoding="utf-8"
        )

        result = {}

        def run_apply():
            try:
                result["rc"] = deploy_task.main(_argv("apply", project_dir))
            except BaseException as exc:  # noqa: BLE001 - reported below
                result["exc"] = exc
            finally:
                result["finished"] = time.monotonic()

        capfd.readouterr()
        started = time.monotonic()
        worker = threading.Thread(target=run_apply, daemon=True)
        worker.start()
        worker.join(timeout=45)
        hung = worker.is_alive()
        if hung:
            # Unblock the apply so it can finish before we fail.
            session2.execute("ROLLBACK")
            worker.join(timeout=60)
        out, err = capfd.readouterr()
        output = out + err

        assert not hung, (
            "dmt apply was still running 45 seconds after it started "
            "despite lock_timeout: 1\n" + output
        )
        assert "exc" not in result, "dmt apply raised: " + repr(result.get("exc"))
        elapsed = result["finished"] - started

        # Then: it exits 1 within 30 seconds, mentioning the lock timeout.
        assert result["rc"] == 1, (
            "expected exit 1, got " + repr(result["rc"]) + "\n" + output
        )
        assert elapsed <= 30, "apply took " + repr(elapsed) + " seconds"
        assert "lock timeout" in output, output

        # After the second session rolls back, "dmt apply" exits 0.
        session2.execute("ROLLBACK")
        session2.close()
        session2 = None

        rc, output = _run(capfd, _argv("apply", project_dir))
        assert rc == 0, "apply after rollback failed:\n" + output
    finally:
        if session2 is not None:
            try:
                session2.execute("ROLLBACK")
            except Exception:
                pass
            try:
                session2.close()
            except Exception:
                pass
        try:
            with psycopg.connect(dsn, autocommit=True) as cleanup:
                cleanup.execute('DROP SCHEMA IF EXISTS "' + schema + '" CASCADE')
        except Exception:
            pass