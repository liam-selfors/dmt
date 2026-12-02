# hotdocs-criterion: sha256:def24e2b7aa0737b482764ef0f7120acc66febb6c1d85d6dbf9d80a63513b188
"""CS-SAFE-005: a postgres lock_timeout makes a blocked "dmt apply" fail fast
with "lock timeout", and a retry succeeds once the blocking session ends."""

import json
import os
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
        "    checks:",
        "      - expression: " + json.dumps("hours > 0 and hours <= 24"),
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
    return "\n".join(lines) + "\n"


def _setup_project(project_dir, dsn, schema):
    _write(os.path.join(project_dir, "dmt_project.yml"), "name: shop\nconfig-version: 1\n")
    profiles = "\n".join([
        "shop:",
        "  target: dev",
        "  outputs:",
        "    dev:",
        "      type: postgres",
        "      dsn: " + json.dumps(dsn),
        "      schema: " + json.dumps(schema),
        "      lock_timeout: 1",
    ]) + "\n"
    _write(os.path.join(project_dir, "profiles.yml"), profiles)
    os.makedirs(os.path.join(project_dir, "models"), exist_ok=True)
    _write(os.path.join(project_dir, "models", "time_entry.yml"), _model_text(False))


def _run(verb_args, project_dir, capfd):
    capfd.readouterr()
    argv = list(verb_args) + ["--project-dir", project_dir, "--profiles-dir", project_dir]
    started = time.monotonic()
    code = deploy_task.main(argv)
    elapsed = time.monotonic() - started
    out, err = capfd.readouterr()
    return code, out + err, elapsed


def test_cs_safe_005_lock_timeout_then_retry(tmp_path, capfd):
    dsn = os.environ.get(DSN_VAR)
    if not dsn:
        pytest.skip(DSN_VAR + " is not set")
    psycopg = pytest.importorskip("psycopg")

    project_dir = str(tmp_path.resolve())
    schema = "dmt_cs_safe_005_" + uuid.uuid4().hex[:12]
    _setup_project(project_dir, dsn, schema)

    blocker = None
    try:
        code, output, _ = _run(["apply"], project_dir, capfd)
        assert code == 0, "initial apply failed:\n" + output

        # Second session: BEGIN, SELECT from time_entry, keep the transaction open.
        blocker = psycopg.connect(dsn, autocommit=True)
        blocker.execute("BEGIN")
        blocker.execute('SELECT * FROM "' + schema + '".time_entry').fetchall()

        _write(os.path.join(project_dir, "models", "time_entry.yml"), _model_text(True))

        code, output, elapsed = _run(["apply"], project_dir, capfd)
        assert code == 1, "expected exit 1 while blocked, got " + repr(code) + ":\n" + output
        assert elapsed < 30, "blocked apply took " + repr(elapsed) + " seconds"
        assert "lock timeout" in output, output

        blocker.execute("ROLLBACK")

        code, output, _ = _run(["apply"], project_dir, capfd)
        assert code == 0, "apply after rollback failed:\n" + output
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