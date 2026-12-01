# hotdocs-criterion: sha256:1f2ff565b81939aeae00f3966e1c2c63b8f5effb3285dd009ded44135f88b7df
"""AC-CONF-005: conformance against postgres passes, the orphan insert is
rejected by the native foreign key, and no scratch schema remains."""

import json
import os

import pytest

import conformance_task


DSN_ENV = "DMT_TEST_POSTGRES_DSN"


def _dsn():
    dsn = os.environ.get(DSN_ENV)
    if not dsn:
        pytest.skip(DSN_ENV + " is not set")
    return dsn


def _schemas(dsn):
    psycopg = pytest.importorskip("psycopg")
    with psycopg.connect(dsn, autocommit=True) as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT schema_name FROM information_schema.schemata")
            schemas = {row[0] for row in cur.fetchall()}
            cur.execute(
                "SELECT table_schema FROM information_schema.tables "
                "WHERE table_name IN ('cf_customer', 'cf_order', 'cf_note')"
            )
            cf_schemas = {row[0] for row in cur.fetchall()}
    return schemas, cf_schemas


def _write_project(project_dir, dsn):
    project_dir.mkdir(parents=True, exist_ok=True)
    (project_dir / "dmt_project.yml").write_text(
        "name: shop\n" + "config-version: 1\n"
    )
    profiles = (
        "shop:\n"
        "  target: dev\n"
        "  outputs:\n"
        "    dev:\n"
        "      type: postgres\n"
        "      dsn: " + json.dumps(dsn) + "\n"
        "      schema: public\n"
        "      threads: 1\n"
    )
    (project_dir / "profiles.yml").write_text(profiles)


def test_conformance_postgres_orphan_rejected_and_scratch_dropped(
    tmp_path, monkeypatch, capsys
):
    dsn = _dsn()
    monkeypatch.delenv("DMT_TARGET", raising=False)
    monkeypatch.delenv("DMT_PROFILES_DIR", raising=False)

    project_dir = tmp_path / "shop"
    _write_project(project_dir, dsn)

    schemas_before, cf_before = _schemas(dsn)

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

    assert rc == 0, output

    # The orphan check passed: not reported failing, not skipped.
    assert "FAIL orphan" not in output, output
    assert "SKIP orphan" not in output, output
    # No check failed or was skipped at all.
    for line in output.splitlines():
        assert not line.startswith("FAIL "), output
        assert not line.startswith("SKIP "), output

    # No scratch schema remains.
    schemas_after, cf_after = _schemas(dsn)
    assert schemas_after - schemas_before == set(), (
        sorted(schemas_after - schemas_before),
        output,
    )
    assert cf_after - cf_before == set(), (sorted(cf_after - cf_before), output)