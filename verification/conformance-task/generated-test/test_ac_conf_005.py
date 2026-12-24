# hotdocs-criterion: sha256:4cfcd269c2abacdc2807507ef49add516e06991d6b95396803972b7aa6591dcc
"""AC-CONF-005: conformance against a real PostgreSQL target.

Given a minimal project "shop" whose postgres profile uses
VAR-DMT-TEST-POSTGRES-DSN (skipped when unset), main(["conformance",
"--project-dir", dir]) returns 0, the orphan check passes because postgres
rejects the insert, and no scratch schema remains.
"""

import json
import os

import pytest

import conformance_task


DSN_ENV = "DMT_TEST_POSTGRES_DSN"


def _user_schemas(psycopg, dsn):
    with psycopg.connect(dsn, autocommit=True) as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT schema_name FROM information_schema.schemata")
            names = set(row[0] for row in cur.fetchall())
    return set(
        n for n in names
        if not n.startswith("pg_temp_") and not n.startswith("pg_toast_temp_")
    )


def _cf_tables(psycopg, dsn):
    with psycopg.connect(dsn, autocommit=True) as conn:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT table_schema, table_name FROM information_schema.tables "
                "WHERE table_name IN ('cf_customer', 'cf_order', 'cf_note')"
            )
            return set((r[0], r[1]) for r in cur.fetchall())


def test_ac_conf_005_postgres_conformance(tmp_path, monkeypatch, capsys):
    dsn = os.environ.get(DSN_ENV)
    if not dsn:
        pytest.skip(DSN_ENV + " is not set")
    psycopg = pytest.importorskip("psycopg")

    project_dir = tmp_path / "shop"
    project_dir.mkdir()
    (project_dir / "dmt_project.yml").write_text(
        "name: shop\nconfig-version: 1\n", encoding="utf-8"
    )
    profiles = (
        "shop:\n"
        "  target: dev\n"
        "  outputs:\n"
        "    dev:\n"
        "      type: postgres\n"
        "      dsn: " + json.dumps(dsn) + "\n"
        "      schema: public\n"
    )
    (project_dir / "profiles.yml").write_text(profiles, encoding="utf-8")

    monkeypatch.delenv("DMT_PROFILES_DIR", raising=False)
    monkeypatch.delenv("DMT_TARGET", raising=False)

    schemas_before = _user_schemas(psycopg, dsn)
    tables_before = _cf_tables(psycopg, dsn)

    code = conformance_task.main(
        ["conformance", "--project-dir", str(project_dir)]
    )
    captured = capsys.readouterr()
    output = captured.out + captured.err

    assert code == 0, output
    assert "FAIL orphan" not in output, output
    assert "SKIP orphan" not in output, output
    assert "FAIL " not in output, output
    assert "SKIP " not in output, output

    schemas_after = _user_schemas(psycopg, dsn)
    leftover = schemas_after - schemas_before
    assert leftover == set(), "scratch schema(s) remain: " + repr(sorted(leftover))

    tables_after = _cf_tables(psycopg, dsn)
    assert tables_after - tables_before == set(), repr(tables_after - tables_before)