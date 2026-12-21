# hotdocs-criterion: sha256:4e0610d65ef4ad24170c24df489847142b20dd18bb3f967ef384a90ee10b2e4a
"""CS-SAFE-005: a postgres apply that waits too long for a lock fails with
"lock timeout" within 30 seconds, and succeeds once the blocking session
rolls back."""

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
        "",
    ]
    return "\n".join(lines)


def _make_project(tmp_path, dsn, schema):
    project = tmp_path / "project"
    project.mkdir()
    (project / "models").mkdir()
    _write(
        str(project / "dmt_project.yml"),
        "name: shop\nconfig-version: 1\n",
    )
    profiles = "\n".join(
        [
            "shop:",
            "  target: dev",
            "  outputs:",
            "    dev:",
            "      type: postgres",
            "      dsn: " + json.dumps(dsn),
            "      schema: " + json.dumps(schema),
            "      lock_timeout: 1",
            "",
        ]
    )
    _write(str(project / "profiles.yml"), profiles)
    _write(str(project / "models" / "time_entry.yml"), _model_text(False))
    return project


def _run(project, verb, *args):
    argv = [verb] + list(args) + [
        "--project-dir",
        str(project),
        "--profiles-dir",
        str(project),
    ]
    return deploy_task.main(argv)


def test_cs_safe_005_lock_timeout_then_apply_succeeds(tmp_path, capfd):
    dsn = os.environ.get(DSN_VAR)
    if not dsn:
        pytest.skip(DSN_VAR + " is not set")
    psycopg = pytest.importorskip("psycopg")

    schema = "dmt_cs_safe_005_" + uuid.uuid4().hex[:10]
    project = _make_project(tmp_path, dsn, schema)

    blocker = None
    try:
        # Given: the time_entry project applied to the postgres target.
        capfd.readouterr()
        code = _run(project, "apply")
        out = capfd.readouterr()
        assert code == 0, "initial apply failed:\n" + out.out + out.err

        # A second session that has run BEGIN, then a SELECT from
        # time_entry, and keeps its transaction open.
        blocker = psycopg.connect(dsn, autocommit=True)
        blocker.execute("BEGIN")
        blocker.execute(
            'SELECT * FROM "' + schema.replace('"', '""') + '".time_entry'
        ).fetchall()

        # When: a nullable column "note" (string) is added and apply runs.
        _write(
            str(project / "models" / "time_entry.yml"), _model_text(True)
        )

        result = {}

        def target():
            try:
                result["code"] = _run(project, "apply")
            except BaseException as exc:  # noqa: BLE001
                result["exc"] = exc

        started = time.monotonic()
        worker = threading.Thread(target=target, daemon=True)
        worker.start()
        worker.join(30)
        elapsed = time.monotonic() - started
        finished_in_time = not worker.is_alive()
        if not finished_in_time:
            # Release the blocker so the apply can finish, then fail.
            blocker.execute("ROLLBACK")
            worker.join(60)
        out = capfd.readouterr()
        output = out.out + out.err

        assert finished_in_time, (
            "dmt apply did not finish within 30 seconds while blocked "
            "(elapsed " + repr(elapsed) + "):\n" + output
        )
        if "exc" in result:
            raise result["exc"]
        assert result.get("code") == 1, (
            "expected exit 1, got " + repr(result.get("code")) + ":\n" + output
        )
        assert "lock timeout" in output, output

        # Then, after the second session rolls back, apply exits 0.
        if finished_in_time:
            blocker.execute("ROLLBACK")
        blocker.close()
        blocker = None

        capfd.readouterr()
        code = _run(project, "apply")
        out = capfd.readouterr()
        assert code == 0, (
            "apply after rollback failed:\n" + out.out + out.err
        )
    finally:
        if blocker is not None:
            try:
                blocker.execute("ROLLBACK")
            except Exception:  # noqa: BLE001
                pass
            try:
                blocker.close()
            except Exception:  # noqa: BLE001
                pass
        try:
            with psycopg.connect(dsn, autocommit=True) as cleanup:
                cleanup.execute(
                    'DROP SCHEMA IF EXISTS "'
                    + schema.replace('"', '""')
                    + '" CASCADE'
                )
        except Exception:  # noqa: BLE001
            pass