# hotdocs-criterion: sha256:5800eefe226841f070505218c0f44dfa2508ec9fa1dad3c64b1b57c40a5789da
import json
import os
import uuid
from pathlib import Path

import pytest

import interop_task


DSN_VAR = "DMT_TEST_POSTGRES_DSN"


@pytest.fixture
def pg_schema():
    dsn = os.environ.get(DSN_VAR)
    if not dsn:
        pytest.skip(DSN_VAR + " is not set")
    psycopg = pytest.importorskip("psycopg")
    schema = "dmt_itask013_" + uuid.uuid4().hex[:12]
    conn = psycopg.connect(dsn, autocommit=True)
    try:
        conn.execute('CREATE SCHEMA "' + schema + '"')
        conn.execute('CREATE TABLE "' + schema + '"."Orders" (id bigint PRIMARY KEY)')
        conn.execute('CREATE TABLE "' + schema + '".orders (id bigint PRIMARY KEY)')
        conn.execute('CREATE TABLE "' + schema + '".customer (id bigint PRIMARY KEY)')
    except Exception:
        conn.close()
        raise
    try:
        yield dsn, schema
    finally:
        try:
            conn.execute('DROP SCHEMA IF EXISTS "' + schema + '" CASCADE')
        finally:
            conn.close()


def _write_project(project_dir, dsn, schema):
    (project_dir / "dmt_project.yml").write_text(
        "name: shop\n" "config-version: 1\n" "profile: shop\n",
        encoding="utf-8",
    )
    profiles = (
        "shop:\n"
        "  target: dev\n"
        "  outputs:\n"
        "    dev:\n"
        "      type: postgres\n"
        "      dsn: " + json.dumps(dsn) + "\n"
        "      schema: " + json.dumps(schema) + "\n"
    )
    (project_dir / "profiles.yml").write_text(profiles, encoding="utf-8")


def test_case_colliding_tables_are_skipped_with_warning(tmp_path, pg_schema, capfd):
    dsn, schema = pg_schema
    project_dir = tmp_path / "shop"
    project_dir.mkdir()
    _write_project(project_dir, dsn, schema)
    out_dir = project_dir / "models"

    rc = interop_task.main(
        [
            "import",
            "warehouse",
            "--project-dir",
            str(project_dir),
            "--profiles-dir",
            str(project_dir),
            "--schema",
            schema,
            "--out",
            "models",
        ]
    )
    captured = capfd.readouterr()

    assert rc == 0, captured.err

    written = [p for p in out_dir.rglob("*") if p.is_file()] if out_dir.exists() else []
    stems = [p.stem for p in written if p.suffix in (".yml", ".yaml")]
    assert "customer" in stems, (written, captured.err)
    assert not any(s.lower() == "orders" for s in stems), written

    lines = [ln.rstrip() for ln in captured.err.splitlines()]
    matching = [
        ln
        for ln in lines
        if ln.startswith("warning: tables ")
        and "Orders" in ln
        and "orders" in ln
        and ln.endswith("so neither was imported")
    ]
    assert matching, captured.err