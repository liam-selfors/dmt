# hotdocs-criterion: sha256:4cfcd269c2abacdc2807507ef49add516e06991d6b95396803972b7aa6591dcc
"""AC-CONF-005: conformance against a real postgres target.

Given a minimal project "shop" whose postgres profile uses
VAR-DMT-TEST-POSTGRES-DSN (skipped when unset), when
main(["conformance", "--project-dir", dir]) runs, then it returns 0,
the orphan check passes because postgres rejects the insert, and no
scratch schema remains.
"""

import json
import os

import pytest

import conformance_task


DSN_ENV = "DMT_TEST_POSTGRES_DSN"


def _dsn():
    value = os.environ.get(DSN_ENV)
    if not value:
        pytest.skip(DSN_ENV + " is not set")
    return value


def _schemas(psycopg, dsn):
    with psycopg.connect(dsn, autocommit=True) as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT nspname FROM pg_namespace")
            return set(row[0].lower() for row in cur.fetchall())


def _write_project(project_dir, dsn):
    project_dir.mkdir(parents=True, exist_ok=True)
    (project_dir / "dmt_project.yml").write_text(
        "name: shop\n" + "config-version: 1\n", encoding="utf-8"
    )
    profiles = (
        "shop:\n"
        + "  target: dev\n"
        + "  outputs:\n"
        + "    dev:\n"
        + "      type: postgres\n"
        + "      dsn: " + json.dumps(dsn) + "\n"
        + "      schema: public\n"
        + "      threads: 1\n"
    )
    (project_dir / "profiles.yml").write_text(profiles, encoding="utf-8")


def test_ac_conf_005_postgres_conformance_passes_and_cleans_up(
    tmp_path, monkeypatch, capsys
):
    dsn = _dsn()
    psycopg = pytest.importorskip("psycopg")

    monkeypatch.delenv("DMT_TARGET", raising=False)
    monkeypatch.delenv("DMT_PROFILES_DIR", raising=False)

    project_dir = tmp_path / "shop"
    _write_project(project_dir, dsn)

    before = _schemas(psycopg, dsn)

    rc = conformance_task.main(
        [
            "conformance",
            "--project-dir",
            str(project_dir),
            "--profiles-dir",
            str(project_dir),
        ]
    )

    captured = capsys.readouterr()
    output = captured.out + captured.err

    after = _schemas(psycopg, dsn)

    assert rc == 0, "conformance returned " + repr(rc) + "; output:\n" + output

    # The orphan check passed: it was neither reported failing nor skipped.
    assert "FAIL orphan" not in output, output
    assert "SKIP orphan" not in output, output
    # No check at all failed or was skipped.
    assert "FAIL " not in output, output
    assert "SKIP " not in output, output

    # No scratch schema remains: every schema present now was present before.
    leftover = sorted(after - before)
    assert leftover == [], "schemas left behind: " + repr(leftover)