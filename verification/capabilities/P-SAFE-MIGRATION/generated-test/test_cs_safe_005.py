# hotdocs-criterion: sha256:149ab169c0dde3f2b4e6c37f6700eec8ea8b1c6916f1f9106b63c2a63293ccec
import json
import os
import threading
import time
import uuid

import pytest

import catalog_introspector
import conformance_task
import connectors
import dependency_graph
import deploy_executor
import deploy_task
import dialect_bigquery
import dialect_databricks
import dialect_duckdb
import dialect_oracle
import dialect_postgres
import dialect_redshift
import dialect_snowflake
import dialect_tsql
import diff_engine
import migration_planner
import type_system


DSN = os.environ.get("DMT_TEST_POSTGRES_DSN")


def _write(path, text):
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(text)


def _model_text(with_note):
    text = (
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
    if with_note:
        text += (
            "      - name: note\n"
            "        type: string\n"
        )
    text += (
        "    checks:\n"
        "      - expression: " + json.dumps("hours > 0 and hours <= 24") + "\n"
    )
    return text


def _run(argv_verb_args, project_dir, capfd):
    capfd.readouterr()
    argv = list(argv_verb_args) + [
        "--project-dir", str(project_dir),
        "--profiles-dir", str(project_dir),
    ]
    code = deploy_task.main(argv)
    out, err = capfd.readouterr()
    return code, out + err


@pytest.mark.skipif(not DSN, reason="DMT_TEST_POSTGRES_DSN is not set")
def test_cs_safe_005_lock_timeout_then_success(tmp_path, capfd):
    psycopg = pytest.importorskip("psycopg")

    schema = "dmt_cs_safe_005_" + uuid.uuid4().hex[:10]
    project_dir = tmp_path / "project"
    project_dir.mkdir()
    (project_dir / "models").mkdir()

    _write(
        project_dir / "dmt_project.yml",
        "name: shop\nconfig-version: 1\n",
    )
    _write(
        project_dir / "profiles.yml",
        "shop:\n"
        "  target: dev\n"
        "  outputs:\n"
        "    dev:\n"
        "      type: postgres\n"
        "      dsn: " + json.dumps(DSN) + "\n"
        "      schema: " + schema + "\n"
        "      lock_timeout: 1\n",
    )
    model_path = project_dir / "models" / "time_entry.yml"
    _write(model_path, _model_text(False))

    blocker = None
    try:
        code, output = _run(["apply"], project_dir, capfd)
        assert code == 0, output

        # Second session: BEGIN, SELECT from time_entry, keep transaction open.
        blocker = psycopg.connect(DSN, autocommit=True)
        blocker.execute("BEGIN")
        blocker.execute('SELECT * FROM "' + schema + '"."time_entry"').fetchall()

        _write(model_path, _model_text(True))

        result = {}

        def target():
            try:
                result["code"] = deploy_task.main([
                    "apply",
                    "--project-dir", str(project_dir),
                    "--profiles-dir", str(project_dir),
                ])
            except BaseException as exc:  # noqa: BLE001
                result["exc"] = exc

        capfd.readouterr()
        started = time.monotonic()
        worker = threading.Thread(target=target, daemon=True)
        worker.start()
        worker.join(timeout=60)
        elapsed = time.monotonic() - started
        if worker.is_alive():
            blocker.execute("ROLLBACK")
            worker.join(timeout=60)
            pytest.fail("dmt apply did not finish within 60 seconds while the lock was held")
        out, err = capfd.readouterr()
        output = out + err

        if "exc" in result:
            raise result["exc"]
        assert result["code"] == 1, output
        assert elapsed <= 30, "apply took " + repr(elapsed) + " seconds"
        assert "lock timeout" in output, output

        # The second session rolls back; apply now succeeds.
        blocker.execute("ROLLBACK")

        code, output = _run(["apply"], project_dir, capfd)
        assert code == 0, output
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
            with psycopg.connect(DSN, autocommit=True) as cleanup:
                cleanup.execute('DROP SCHEMA IF EXISTS "' + schema + '" CASCADE')
        except Exception:
            pass