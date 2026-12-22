# hotdocs-criterion: sha256:40eea70c490240c805f96150be6f18761cae57fa53928c76d516365fc8b342ac
"""CS-SAFE-005: a held lock makes "dmt apply" fail with a lock timeout
within 30 seconds; after the lock is released, "dmt apply" succeeds."""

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
    _write(
        os.path.join(project_dir, "dmt_project.yml"),
        "name: shop\nconfig-version: 1\n",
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
    _write(os.path.join(project_dir, "profiles.yml"), profiles)
    os.makedirs(os.path.join(project_dir, "models"), exist_ok=True)
    _write(os.path.join(project_dir, "models", "time_entry.yml"), _model_text(False))


def _run(verb_args, project_dir, capfd):
    capfd.readouterr()
    argv = list(verb_args) + ["--project-dir", project_dir, "--profiles-dir", project_dir]
    rc = deploy_task.main(argv)
    captured = capfd.readouterr()
    return rc, captured.out + captured.err


def _quote_ident(name):
    return '"' + name.replace('"', '""') + '"'


def test_cs_safe_005_lock_timeout_then_success(tmp_path, capfd):
    dsn = os.environ.get(DSN_VAR)
    if not dsn:
        pytest.skip(DSN_VAR + " is not set")
    psycopg = pytest.importorskip("psycopg")

    schema = "dmt_cs_safe_005_" + uuid.uuid4().hex[:10]
    project_dir = str(tmp_path / "project")
    os.makedirs(project_dir)
    _write_project(project_dir, dsn, schema)

    blocker = None
    try:
        rc, out = _run(["apply"], project_dir, capfd)
        assert rc == 0, "initial apply failed:\n" + out

        # Second session: BEGIN, SELECT from time_entry, keep the transaction open.
        blocker = psycopg.connect(dsn, autocommit=True)
        bcur = blocker.cursor()
        bcur.execute("BEGIN")
        bcur.execute("SELECT * FROM " + _quote_ident(schema) + ".time_entry")
        bcur.fetchall()

        # Add the nullable column "note" (string).
        _write(os.path.join(project_dir, "models", "time_entry.yml"), _model_text(True))

        capfd.readouterr()
        result = {}

        def run_apply():
            try:
                result["rc"] = deploy_task.main(
                    ["apply", "--project-dir", project_dir, "--profiles-dir", project_dir]
                )
            except BaseException as exc:  # pragma: no cover - reported below
                result["exc"] = exc

        started = time.monotonic()
        worker = threading.Thread(target=run_apply, daemon=True)
        worker.start()
        worker.join(timeout=30)
        elapsed = time.monotonic() - started
        hung = worker.is_alive()
        if hung:
            # Release the lock so the apply can finish, then fail.
            bcur.execute("ROLLBACK")
            worker.join(timeout=60)
        captured = capfd.readouterr()
        out = captured.out + captured.err

        assert not hung, "dmt apply did not finish within 30 seconds:\n" + out
        assert "exc" not in result, "dmt apply raised: " + repr(result.get("exc")) + "\n" + out
        assert elapsed < 30, "dmt apply took " + repr(elapsed) + " seconds"
        assert result["rc"] == 1, "expected exit 1, got " + repr(result["rc"]) + ":\n" + out
        assert "lock timeout" in out.lower(), "output lacks 'lock timeout':\n" + out

        # The second session rolls back; the apply now succeeds.
        bcur.execute("ROLLBACK")
        rc, out = _run(["apply"], project_dir, capfd)
        assert rc == 0, "apply after rollback failed:\n" + out
    finally:
        if blocker is not None:
            try:
                blocker.close()
            except Exception:
                pass
        try:
            with psycopg.connect(dsn, autocommit=True) as conn:
                conn.execute("DROP SCHEMA IF EXISTS " + _quote_ident(schema) + " CASCADE")
        except Exception:
            pass