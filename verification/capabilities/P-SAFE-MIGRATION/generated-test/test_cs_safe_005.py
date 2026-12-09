# hotdocs-criterion: sha256:c538b0e9e648957238eb628861fed871fcc6f8e819271e59f39bb9d9a4cc79be
"""CS-SAFE-005: a postgres apply that waits on a lock longer than the
target's lock_timeout fails with "lock timeout" (exit 1, within 30 s);
once the blocking session rolls back, the same apply succeeds."""

import json
import os
import threading
import time
import uuid

import pytest

import deploy_task


DSN_VAR = "DMT_TEST_POSTGRES_DSN"


def _write(path, text):
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(text)


def _write_project(project_dir, dsn, schema):
    _write(
        os.path.join(project_dir, "dmt_project.yml"),
        "name: shop\nconfig-version: 1\n",
    )
    _write(
        os.path.join(project_dir, "profiles.yml"),
        "shop:\n"
        "  target: dev\n"
        "  outputs:\n"
        "    dev:\n"
        "      type: postgres\n"
        "      dsn: " + json.dumps(dsn) + "\n"
        "      schema: " + json.dumps(schema) + "\n"
        "      lock_timeout: 1\n",
    )
    os.makedirs(os.path.join(project_dir, "models"), exist_ok=True)


def _write_model(project_dir, with_note):
    text = (
        "version: 1\n"
        "entities:\n"
        "  - name: time_entry\n"
        "    columns:\n"
        "      - {name: id, type: bigint, primary_key: true}\n"
        "      - {name: hours, type: integer}\n"
    )
    if with_note:
        text += "      - {name: note, type: string}\n"
    text += (
        "    checks:\n"
        "      - {expression: \"hours > 0 and hours <= 24\"}\n"
    )
    _write(os.path.join(project_dir, "models", "time_entry.yml"), text)


def _argv(verb, project_dir):
    return [verb, "--project-dir", project_dir, "--profiles-dir", project_dir]


def _run(capfd, verb, project_dir):
    capfd.readouterr()
    rc = deploy_task.main(_argv(verb, project_dir))
    captured = capfd.readouterr()
    return rc, captured.out + captured.err


def test_cs_safe_005_lock_timeout_then_success(tmp_path, capfd):
    dsn = os.environ.get(DSN_VAR)
    if not dsn:
        pytest.skip(DSN_VAR + " is not set")
    psycopg = pytest.importorskip("psycopg")

    project_dir = str(tmp_path)
    schema = "dmt_cs_safe_005_" + uuid.uuid4().hex[:12]
    _write_project(project_dir, dsn, schema)
    _write_model(project_dir, with_note=False)

    admin = psycopg.connect(dsn, autocommit=True)
    blocker = None
    try:
        # Given: the time_entry project applied to the postgres target.
        rc, out = _run(capfd, "apply", project_dir)
        assert rc == 0, out

        # A second session runs BEGIN, then a SELECT from time_entry,
        # and keeps its transaction open.
        blocker = psycopg.connect(dsn, autocommit=True)
        blocker.execute("BEGIN")
        blocker.execute('SELECT * FROM "' + schema + '".time_entry').fetchall()

        # When: a nullable column "note" (string) is added and apply runs.
        _write_model(project_dir, with_note=True)

        capfd.readouterr()
        result = {}

        def run_apply():
            try:
                result["rc"] = deploy_task.main(_argv("apply", project_dir))
            except BaseException as exc:  # surfaced below
                result["exc"] = exc

        started = time.monotonic()
        worker = threading.Thread(target=run_apply, daemon=True)
        worker.start()
        worker.join(30)
        elapsed = time.monotonic() - started
        hung = worker.is_alive()
        if hung:
            # Release the lock so the apply can finish, then fail.
            blocker.rollback()
            worker.join(60)
        captured = capfd.readouterr()
        out = captured.out + captured.err

        assert not hung, "dmt apply did not finish within 30 seconds:\n" + out
        assert "exc" not in result, repr(result.get("exc")) + "\n" + out
        assert elapsed < 30, out
        assert result["rc"] == 1, out
        assert "lock timeout" in out.lower(), out

        # After the second session rolls back, apply exits 0.
        blocker.rollback()
        rc, out = _run(capfd, "apply", project_dir)
        assert rc == 0, out

        cols = admin.execute(
            "SELECT column_name FROM information_schema.columns "
            "WHERE table_schema = %s AND table_name = 'time_entry'",
            (schema,),
        ).fetchall()
        assert "note" in {row[0] for row in cols}
    finally:
        if blocker is not None:
            try:
                blocker.rollback()
            except Exception:
                pass
            blocker.close()
        try:
            admin.execute('DROP SCHEMA IF EXISTS "' + schema + '" CASCADE')
        finally:
            admin.close()