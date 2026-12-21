# hotdocs-criterion: sha256:e4fd9837b2788351387623c77088943e6d755338ae66692f5b3cfe667e67ca67
"""CS-SAFE-005: an apply that waits longer than the target's lock_timeout
for a lock fails with exit 1 and reports "lock timeout"; once the blocking
session rolls back, the same apply succeeds."""

import json
import os
import threading
import time
import uuid

import pytest

import deploy_task


DSN_VAR = "DMT_TEST_POSTGRES_DSN"


def _write(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(text)


def _write_project(project_dir, dsn, schema, with_note):
    _write(
        os.path.join(project_dir, "dmt_project.yml"),
        "name: shop\n" + "config-version: 1\n",
    )
    _write(
        os.path.join(project_dir, "profiles.yml"),
        "shop:\n"
        + "  target: dev\n"
        + "  outputs:\n"
        + "    dev:\n"
        + "      type: postgres\n"
        + "      dsn: " + json.dumps(dsn) + "\n"
        + "      schema: " + json.dumps(schema) + "\n"
        + "      lock_timeout: 1\n",
    )
    model = (
        "version: 1\n"
        + "entities:\n"
        + "  - name: time_entry\n"
        + "    columns:\n"
        + "      - name: id\n"
        + "        type: bigint\n"
        + "        primary_key: true\n"
        + "      - name: hours\n"
        + "        type: integer\n"
    )
    if with_note:
        model += (
            "      - name: note\n"
            + "        type: string\n"
        )
    model += (
        "    checks:\n"
        + "      - expression: " + json.dumps("hours > 0 and hours <= 24") + "\n"
    )
    _write(os.path.join(project_dir, "models", "time_entry.yml"), model)


def _run(verb, project_dir, *args):
    argv = [verb] + list(args) + [
        "--project-dir", project_dir,
        "--profiles-dir", project_dir,
    ]
    return deploy_task.main(argv)


@pytest.fixture
def pg():
    dsn = os.environ.get(DSN_VAR)
    if not dsn:
        pytest.skip(DSN_VAR + " is not set")
    psycopg = pytest.importorskip("psycopg")
    schema = "dmt_cs_safe_005_" + uuid.uuid4().hex[:10]
    yield psycopg, dsn, schema
    try:
        with psycopg.connect(dsn, autocommit=True) as admin:
            admin.execute('DROP SCHEMA IF EXISTS "' + schema + '" CASCADE')
    except Exception:
        pass


def test_cs_safe_005_lock_timeout_then_success(pg, tmp_path, capfd):
    psycopg, dsn, schema = pg
    project_dir = str(tmp_path / "project")
    os.makedirs(project_dir)

    # Given: the time_entry project applied to a postgres target with lock_timeout: 1.
    _write_project(project_dir, dsn, schema, with_note=False)
    rc = _run("apply", project_dir)
    out = capfd.readouterr()
    assert rc == 0, "initial apply failed:\n" + out.out + out.err

    # A second session runs BEGIN, then a SELECT from time_entry, and stays open.
    blocker = psycopg.connect(dsn, autocommit=True)
    try:
        blocker.execute("BEGIN")
        blocker.execute('SELECT * FROM "' + schema + '"."time_entry"').fetchall()

        # When: a nullable column "note" (string) is added and "dmt apply" runs.
        _write_project(project_dir, dsn, schema, with_note=True)

        result = {}

        def runner():
            start = time.monotonic()
            try:
                result["rc"] = _run("apply", project_dir)
            except BaseException as exc:  # surfaced below
                result["exc"] = exc
            result["elapsed"] = time.monotonic() - start

        worker = threading.Thread(target=runner, daemon=True)
        worker.start()
        worker.join(60)
        hung = worker.is_alive()
        if hung:
            # Unblock the apply so the test can finish, then fail.
            blocker.rollback()
            worker.join(120)
        out = capfd.readouterr()
        output = out.out + out.err

        assert not hung, "dmt apply did not return while the lock was held:\n" + output
        if "exc" in result:
            raise result["exc"]

        # Then: it exits 1 within 30 seconds and its output contains "lock timeout".
        assert result["rc"] == 1, "expected exit 1, got " + repr(result["rc"]) + ":\n" + output
        assert result["elapsed"] < 30, "apply took " + repr(result["elapsed"]) + " seconds"
        assert "lock timeout" in output.lower(), output

        # After the second session rolls back, "dmt apply" exits 0.
        blocker.rollback()
    finally:
        blocker.close()

    rc = _run("apply", project_dir)
    out = capfd.readouterr()
    assert rc == 0, "apply after rollback failed:\n" + out.out + out.err