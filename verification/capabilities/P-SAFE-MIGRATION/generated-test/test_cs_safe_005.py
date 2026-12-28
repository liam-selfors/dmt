# hotdocs-criterion: sha256:9f32cbc4641a5c0ee878a5f042f92225194479062c1ee6b1468b8aee898183d9
"""CS-SAFE-005: a held lock makes "dmt apply" fail fast with a lock timeout.

Given that time_entry project applied to a postgres target whose output
  sets lock_timeout: 1, and a second database session that has run
  "BEGIN" and then a SELECT from time_entry and keeps its transaction
  open
When a nullable column "note" (string) is added to time_entry and
  "dmt apply" runs
Then it exits 1 within 30 seconds and its output contains "lock timeout";
  after the second session rolls back, "dmt apply" exits 0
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


def _quote_ident(name):
    return '"' + name.replace('"', '""') + '"'


def _write_project(project_dir, dsn, schema, with_note):
    project_dir = Path(project_dir)
    (project_dir / "dmt_project.yml").write_text(
        "name: shop\n" + "config-version: 1\n", encoding="utf-8"
    )
    (project_dir / "profiles.yml").write_text(
        "shop:\n"
        + "  target: dev\n"
        + "  outputs:\n"
        + "    dev:\n"
        + "      type: postgres\n"
        + "      dsn: " + json.dumps(dsn) + "\n"
        + "      schema: " + json.dumps(schema) + "\n"
        + "      lock_timeout: 1\n",
        encoding="utf-8",
    )
    models = project_dir / "models"
    models.mkdir(exist_ok=True)
    text = (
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
        text += "      - name: note\n" + "        type: string\n"
    text += (
        "    checks:\n"
        + "      - expression: " + json.dumps("hours > 0 and hours <= 24") + "\n"
    )
    (models / "time_entry.yml").write_text(text, encoding="utf-8")


def _run(verb_args, project_dir, capfd):
    capfd.readouterr()
    argv = list(verb_args) + [
        "--project-dir", str(project_dir),
        "--profiles-dir", str(project_dir),
    ]
    rc = deploy_task.main(argv)
    captured = capfd.readouterr()
    return rc, (captured.out or "") + (captured.err or "")


def test_cs_safe_005_lock_timeout_then_success(tmp_path, capfd):
    dsn = os.environ.get(DSN_VAR)
    if not dsn:
        pytest.skip(DSN_VAR + " is not set")
    psycopg = pytest.importorskip("psycopg")

    schema = "dmt_cs_safe_005_" + uuid.uuid4().hex[:12]
    project_dir = tmp_path / "project"
    project_dir.mkdir()

    blocker = None
    watchdog = None
    try:
        _write_project(project_dir, dsn, schema, with_note=False)
        rc, out = _run(["apply"], project_dir, capfd)
        assert rc == 0, "initial apply failed:\n" + out

        # Second session: BEGIN, SELECT from time_entry, keep the transaction open.
        blocker = psycopg.connect(dsn, autocommit=True)
        blocker.execute("BEGIN")
        blocker.execute(
            "SELECT * FROM " + _quote_ident(schema) + "." + _quote_ident("time_entry")
        ).fetchall()

        # Safety net so a missing lock_timeout cannot hang the test forever.
        def _release():
            try:
                blocker.close()
            except Exception:
                pass

        watchdog = threading.Timer(120.0, _release)
        watchdog.daemon = True
        watchdog.start()

        _write_project(project_dir, dsn, schema, with_note=True)
        started = time.monotonic()
        rc, out = _run(["apply"], project_dir, capfd)
        elapsed = time.monotonic() - started

        assert rc == 1, "expected exit 1, got " + repr(rc) + ":\n" + out
        assert elapsed < 30, "apply took " + repr(elapsed) + " seconds"
        assert "lock timeout" in out.lower(), out

        watchdog.cancel()
        blocker.rollback()

        rc, out = _run(["apply"], project_dir, capfd)
        assert rc == 0, "apply after rollback failed:\n" + out
    finally:
        if watchdog is not None:
            watchdog.cancel()
        if blocker is not None:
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