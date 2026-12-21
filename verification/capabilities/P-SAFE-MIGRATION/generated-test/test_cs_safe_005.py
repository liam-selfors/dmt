# hotdocs-criterion: sha256:fc110e1df9a87b60ca9e781487e7e46d5d7c187b028bd1d3adf91a81f08503f8
"""CS-SAFE-005: a postgres apply blocked by another session's lock fails with
"lock timeout" within the target's lock_timeout, and succeeds once the other
session releases its lock."""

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


def _write(path, text):
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(text)


def _model_text(with_note):
    text = (
        "version: 1\n"
        "entities:\n"
        "  - name: time_entry\n"
        "    checks:\n"
        "      - expression: " + json.dumps("hours > 0 and hours <= 24") + "\n"
        "    columns:\n"
        "      - name: id\n"
        "        type: bigint\n"
        "        primary_key: true\n"
        "      - name: hours\n"
        "        type: integer\n"
    )
    if with_note:
        text += (
            "      - name: note\n"
            "        type: string\n"
        )
    return text


def _make_project(project_dir, dsn, schema):
    os.makedirs(os.path.join(project_dir, "models"), exist_ok=True)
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
    _write(os.path.join(project_dir, "models", "time_entry.yml"), _model_text(False))


def _run(verb_args, project_dir, capfd):
    capfd.readouterr()
    argv = list(verb_args) + [
        "--project-dir", project_dir,
        "--profiles-dir", project_dir,
    ]
    rc = deploy_task.main(argv)
    out, err = capfd.readouterr()
    return rc, out + err


def _drop_schema(psycopg, dsn, schema):
    try:
        with psycopg.connect(dsn, autocommit=True) as conn:
            conn.execute('DROP SCHEMA IF EXISTS "' + schema + '" CASCADE')
    except Exception:
        pass


def test_cs_safe_005_lock_timeout_then_success(tmp_path, capfd):
    dsn = os.environ.get(DSN_VAR)
    if not dsn:
        pytest.skip(DSN_VAR + " is not set")
    psycopg = pytest.importorskip("psycopg")

    schema = "dmt_cs_safe_005_" + uuid.uuid4().hex[:10]
    project_dir = str(tmp_path / "project")
    _make_project(project_dir, dsn, schema)

    blocker = None
    try:
        # Given: the time_entry project applied to the postgres target.
        rc, output = _run(["apply"], project_dir, capfd)
        assert rc == 0, "initial apply failed:\n" + output

        # A second session that has run BEGIN and a SELECT, transaction open.
        blocker = psycopg.connect(dsn, autocommit=True)
        blocker.execute("BEGIN")
        blocker.execute('SELECT * FROM "' + schema + '"."time_entry"').fetchall()

        # When: a nullable column "note" (string) is added and apply runs.
        _write(
            os.path.join(project_dir, "models", "time_entry.yml"),
            _model_text(True),
        )

        capfd.readouterr()
        argv = ["apply", "--project-dir", project_dir, "--profiles-dir", project_dir]
        outcome = {}

        def runner():
            try:
                outcome["rc"] = deploy_task.main(argv)
            except BaseException as exc:  # recorded and reported below
                outcome["exc"] = exc

        started = time.monotonic()
        thread = threading.Thread(target=runner, daemon=True)
        thread.start()
        thread.join(30)
        elapsed = time.monotonic() - started
        hung = thread.is_alive()
        if hung:
            # Release the lock so the blocked apply can finish, then fail.
            blocker.execute("ROLLBACK")
            thread.join(60)
        out, err = capfd.readouterr()
        output = out + err

        assert not hung, "dmt apply did not finish within 30 seconds:\n" + output
        assert "exc" not in outcome, "dmt apply raised: " + repr(outcome.get("exc"))
        assert elapsed < 30, "dmt apply took " + repr(elapsed) + " seconds"

        # Then: it exits 1 and its output contains "lock timeout".
        assert outcome["rc"] == 1, (
            "expected exit 1, got " + repr(outcome["rc"]) + ":\n" + output
        )
        assert "lock timeout" in output, output

        # After the second session rolls back, apply exits 0.
        blocker.execute("ROLLBACK")
        blocker.close()
        blocker = None

        rc, output = _run(["apply"], project_dir, capfd)
        assert rc == 0, "apply after rollback failed:\n" + output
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
        _drop_schema(psycopg, dsn, schema)