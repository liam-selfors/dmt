# hotdocs-criterion: sha256:7572c847d34642f15a631e88a59abe992c902552ec8fb67ca2550277672029b6
import json
import os

import pytest

import conformance_task


DSN_ENV = "DMT_TEST_POSTGRES_DSN"


def _schemas(psycopg, dsn):
    conn = psycopg.connect(dsn, autocommit=True)
    try:
        cur = conn.cursor()
        cur.execute("SELECT schema_name FROM information_schema.schemata")
        return {row[0] for row in cur.fetchall()}
    finally:
        conn.close()


def test_conformance_postgres_orphan_rejected_and_scratch_schema_dropped(tmp_path, capsys):
    dsn = os.environ.get(DSN_ENV)
    if not dsn:
        pytest.skip(DSN_ENV + " is not set")
    psycopg = pytest.importorskip("psycopg")

    project_dir = tmp_path / "shop"
    project_dir.mkdir()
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
    lines = [line.strip() for line in output.splitlines()]

    assert rc == 0, output
    assert not any(line.startswith("FAIL orphan") for line in lines), output
    assert not any(line.startswith("FAIL ") for line in lines), output
    assert not any(line.startswith("SKIP ") for line in lines), output

    after = _schemas(psycopg, dsn)
    leftover = after - before
    assert leftover == set(), "scratch schema(s) remain: " + repr(sorted(leftover))