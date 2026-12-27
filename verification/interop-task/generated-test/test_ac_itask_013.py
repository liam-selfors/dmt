# hotdocs-criterion: sha256:eaab65c8f89ccba233b7ca4447bfba80548aa0682e8cf570f81f884d94489d90
import json
import os
import uuid
from pathlib import Path

import pytest

import interop_task


DSN_VAR = "DMT_TEST_POSTGRES_DSN"


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


@pytest.fixture
def pg_schema():
    dsn = os.environ.get(DSN_VAR)
    if not dsn:
        pytest.skip(DSN_VAR + " is not set")
    psycopg = pytest.importorskip("psycopg")
    schema = "dmt_itask_013_" + uuid.uuid4().hex[:12]
    conn = psycopg.connect(dsn, autocommit=True)
    try:
        conn.execute('CREATE SCHEMA "' + schema + '"')
        conn.execute('CREATE TABLE "' + schema + '"."Orders" (id bigint primary key)')
        conn.execute('CREATE TABLE "' + schema + '".orders (id bigint primary key)')
        conn.execute('CREATE TABLE "' + schema + '".customer (id bigint primary key)')
        yield dsn, schema
    finally:
        try:
            conn.execute('DROP SCHEMA IF EXISTS "' + schema + '" CASCADE')
        finally:
            conn.close()


def test_ac_itask_013_case_colliding_tables_are_skipped_with_warning(
    pg_schema, tmp_path, capsys, monkeypatch
):
    dsn, schema = pg_schema
    monkeypatch.delenv("DMT_PROFILES_DIR", raising=False)
    monkeypatch.delenv("DMT_TARGET", raising=False)

    project_dir = tmp_path / "shop"
    project_dir.mkdir()
    (project_dir / "dmt_project.yml").write_text(
        "name: shop\n" + "config-version: 1\n" + "profile: shop\n",
        encoding="utf-8",
    )
    (project_dir / "profiles.yml").write_text(
        "shop:\n"
        + "  target: dev\n"
        + "  outputs:\n"
        + "    dev:\n"
        + "      type: postgres\n"
        + "      dsn: " + json.dumps(dsn) + "\n"
        + "      schema: " + json.dumps(schema) + "\n",
        encoding="utf-8",
    )

    capsys.readouterr()
    rc = interop_task.main(
        [
            "import",
            "warehouse",
            "--project-dir",
            str(project_dir),
            "--schema",
            schema,
            "--out",
            "models",
        ]
    )
    captured = capsys.readouterr()

    assert rc == 0, "stdout:\n" + captured.out + "\nstderr:\n" + captured.err

    out_dir = project_dir / "models"
    assert out_dir.is_dir(), "no output directory written"
    written = [p for p in out_dir.rglob("*") if p.is_file()]
    stems = [p.stem for p in written if p.suffix in (".yml", ".yaml")]

    assert any(s == "customer" for s in stems), (
        "no model file for customer among " + repr([str(p) for p in written])
    )
    assert not any(s.lower() == "orders" for s in stems), (
        "a model file was written for an orders table: "
        + repr([str(p) for p in written])
    )

    lines = captured.err.splitlines()
    matching = [
        line
        for line in lines
        if line.startswith("warning: tables ")
        and "Orders" in line
        and "orders" in line
        and line.rstrip().endswith("so neither was imported")
    ]
    assert matching, "no matching warning line in stderr:\n" + captured.err