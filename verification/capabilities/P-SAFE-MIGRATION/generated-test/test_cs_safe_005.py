# hotdocs-criterion: sha256:bcd046505070233f50a574639e51c07157f09de7bb4d286467c050abda9b2d01
"""CS-SAFE-005: a held lock makes "dmt apply" fail fast with a lock timeout,
and the apply succeeds once the lock is released (P-SAFE-MIGRATION)."""

import json
import os
import time
import uuid
from pathlib import Path

import pytest

import deploy_task

DSN_VAR = "DMT_TEST_POSTGRES_DSN"


MODEL_BASE = (
    "version: 1\n"
    "entities:\n"
    "  - name: time_entry\n"
    "    columns:\n"
    "      - name: id\n"
    "        type: bigint\n"
    "        primary_key: true\n"
    "      - name: hours\n"
    "        type: integer\n"
)

MODEL_NOTE = (
    "      - name: note\n"
    "        type: string\n"
)

MODEL_CHECKS = (
    "    checks:\n"
    "      - expression: \"hours > 0 and hours <= 24\"\n"
)


def write_project(project_dir, dsn, schema, with_note):
    project_dir = Path(project_dir)
    (project_dir / "models").mkdir(parents=True, exist_ok=True)
    (project_dir / "dmt_project.yml").write_text(
        "name: shop\n" + "config-version: 1\n"
    )
    (project_dir / "profiles.yml").write_text(
        "shop:\n"
        + "  target: dev\n"
        + "  outputs:\n"
        + "    dev:\n"
        + "      type: postgres\n"
        + "      dsn: " + json.dumps(dsn) + "\n"
        + "      schema: " + schema + "\n"
        + "      lock_timeout: 1\n"
    )
    model = MODEL_BASE + (MODEL_NOTE if with_note else "") + MODEL_CHECKS
    (project_dir / "models" / "time_entry.yml").write_text(model)


def run_dmt(verb_args, project_dir, capfd):
    capfd.readouterr()
    argv = list(verb_args) + [
        "--project-dir",
        str(project_dir),
        "--profiles-dir",
        str(project_dir),
    ]
    rc = deploy_task.main(argv)
    captured = capfd.readouterr()
    return rc, captured.out + captured.err


def test_cs_safe_005_lock_timeout_then_success(tmp_path, capfd):
    dsn = os.environ.get(DSN_VAR)
    if not dsn:
        pytest.skip(DSN_VAR + " is not set")
    psycopg = pytest.importorskip("psycopg")

    schema = "dmt_cs_safe_005_" + uuid.uuid4().hex[:12]
    project_dir = tmp_path / "project"
    project_dir.mkdir()

    session = None
    try:
        write_project(project_dir, dsn, schema, with_note=False)
        rc, out = run_dmt(["apply"], project_dir, capfd)
        assert rc == 0, "initial apply failed:\n" + out

        # Second session holds an ACCESS SHARE lock on time_entry.
        session = psycopg.connect(dsn, autocommit=True)
        session.execute("BEGIN")
        session.execute('SELECT * FROM "' + schema + '"."time_entry"')

        write_project(project_dir, dsn, schema, with_note=True)
        started = time.monotonic()
        rc, out = run_dmt(["apply"], project_dir, capfd)
        elapsed = time.monotonic() - started

        assert rc == 1, "expected exit 1, got " + repr(rc) + ":\n" + out
        assert elapsed < 30, "apply took " + repr(elapsed) + " seconds"
        assert "lock timeout" in out.lower(), out

        session.execute("ROLLBACK")
        session.close()
        session = None

        rc, out = run_dmt(["apply"], project_dir, capfd)
        assert rc == 0, "apply after rollback failed:\n" + out
    finally:
        if session is not None:
            try:
                session.execute("ROLLBACK")
            except Exception:
                pass
            try:
                session.close()
            except Exception:
                pass
        with psycopg.connect(dsn, autocommit=True) as cleanup:
            cleanup.execute('DROP SCHEMA IF EXISTS "' + schema + '" CASCADE')