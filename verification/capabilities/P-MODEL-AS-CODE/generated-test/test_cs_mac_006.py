# hotdocs-criterion: sha256:58d73f0efefe25c57b5587a630c59fceedc5404f3006b57993fb6e3ad10d1582
"""CS-MAC-006: a PostgreSQL extension in its own schema, an index with a
method and operator class, a safe rebuild when they change, and a plain
index with warnings on duckdb."""

import json
import os
import uuid

import pytest

import dmt_cli


PROJECT = "cs_mac_006"


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _connect(dsn):
    try:
        import psycopg  # type: ignore

        conn = psycopg.connect(dsn, autocommit=True)
        return conn
    except ImportError:
        pass
    try:
        import psycopg2  # type: ignore
    except ImportError:
        pytest.skip("no PostgreSQL driver (psycopg or psycopg2) installed")
    conn = psycopg2.connect(dsn)
    conn.autocommit = True
    return conn


def _query(conn, sql, params=()):
    cur = conn.cursor()
    try:
        cur.execute(sql, params)
        try:
            return cur.fetchall()
        except Exception:
            return []
    finally:
        cur.close()


def _execute(conn, sql):
    cur = conn.cursor()
    try:
        cur.execute(sql)
    finally:
        cur.close()


def _write_project(project_dir, x_schema):
    text = (
        "name: " + PROJECT + "\n"
        "config-version: 1\n"
        "postgres:\n"
        "  extensions:\n"
        "    - name: pg_trgm\n"
        "      schema: " + json.dumps(x_schema) + "\n"
    )
    (project_dir / "dmt_project.yml").write_text(text)


def _write_profiles(project_dir, dsn, pg_schema, duck_path):
    text = (
        PROJECT + ":\n"
        "  target: pg\n"
        "  outputs:\n"
        "    pg:\n"
        "      type: postgres\n"
        "      dsn: " + json.dumps(dsn) + "\n"
        "      schema: " + json.dumps(pg_schema) + "\n"
        "    duck:\n"
        "      type: duckdb\n"
        "      path: " + json.dumps(duck_path) + "\n"
        "      schema: main\n"
    )
    (project_dir / "profiles.yml").write_text(text)


def _write_model(project_dir, method, opclass):
    models = project_dir / "models"
    models.mkdir(exist_ok=True)
    text = (
        "version: 1\n"
        "entities:\n"
        "  - name: candidate\n"
        "    columns:\n"
        "      - name: id\n"
        "        type: bigint\n"
        "        primary_key: true\n"
        "      - name: label\n"
        "        type: string\n"
        "        nullable: false\n"
        "    indexes:\n"
        "      - name: ix_label\n"
        "        columns: [label]\n"
        "        postgres:\n"
        "          method: " + method + "\n"
        "          opclass: [" + opclass + "]\n"
    )
    (models / "candidate.yml").write_text(text)


def _run(capsys, project_dir, verb, *extra, target="pg"):
    argv = [
        verb,
        "--project-dir",
        str(project_dir),
        "--profiles-dir",
        str(project_dir),
        "--target",
        target,
    ] + list(extra)
    capsys.readouterr()
    code = dmt_cli.main(argv)
    out = capsys.readouterr()
    return code, out.out + "\n" + out.err


def _index_info(conn, table_schema):
    rows = _query(
        conn,
        "SELECT am.amname, opn.nspname, oc.opcname "
        "FROM pg_class i "
        "JOIN pg_namespace ns ON ns.oid = i.relnamespace "
        "JOIN pg_index ix ON ix.indexrelid = i.oid "
        "JOIN pg_am am ON am.oid = i.relam "
        "JOIN pg_opclass oc ON oc.oid = ix.indclass[0] "
        "JOIN pg_namespace opn ON opn.oid = oc.opcnamespace "
        "WHERE i.relname = 'ix_label' AND ns.nspname = %s",
        (table_schema,),
    )
    return rows


def test_cs_mac_006_extension_schema_and_index_opclass(tmp_path, capsys):
    dsn = os.environ.get("DMT_TEST_POSTGRES_DSN")
    if not dsn:
        pytest.skip("DMT_TEST_POSTGRES_DSN is not set")

    conn = _connect(dsn)
    try:
        installed = _query(
            conn, "SELECT 1 FROM pg_extension WHERE extname = 'pg_trgm'"
        )
        if installed:
            pytest.skip("pg_trgm is already installed")

        suffix = uuid.uuid4().hex[:10]
        pg_schema = "dmt_cs_mac_006_" + suffix
        x_schema = "dmt_cs_mac_006_x_" + suffix

        project_dir = tmp_path / "proj"
        project_dir.mkdir()
        duck_path = str(tmp_path / "cs_mac_006.duckdb")
        _write_project(project_dir, x_schema)
        _write_profiles(project_dir, dsn, pg_schema, duck_path)
        _write_model(project_dir, "gin", "gin_trgm_ops")

        try:
            # --- first apply on postgres ---
            code, text = _run(capsys, project_dir, "apply")
            assert code == 0, text
            assert "Converged: a fresh plan has no changes." in text, text

            ext = _query(
                conn,
                "SELECT n.nspname FROM pg_extension e "
                "JOIN pg_namespace n ON n.oid = e.extnamespace "
                "WHERE e.extname = 'pg_trgm'",
            )
            assert ext, "pg_trgm is not installed"
            assert ext[0][0] == x_schema

            info = _index_info(conn, pg_schema)
            assert info, "index ix_label not found"
            amname, op_ns, op_name = info[0]
            assert amname == "gin"
            assert op_ns == x_schema
            assert op_name == "gin_trgm_ops"

            code, text = _run(capsys, project_dir, "plan", "--detailed-exitcode")
            assert code == 0, text

            # --- change method and opclass ---
            _write_model(project_dir, "gist", "gist_trgm_ops")
            code, text = _run(capsys, project_dir, "plan")
            assert code == 0, text
            lines = [l.lower() for l in text.splitlines()]
            ix_lines = [l for l in lines if "ix_label" in l]
            assert any("drop" in l for l in ix_lines), text
            assert any("create" in l for l in ix_lines), text
            assert "safe" in text.lower(), text
            assert not any(
                "destructive" in l for l in ix_lines
            ), text

            code, text = _run(capsys, project_dir, "apply")
            assert code == 0, text
            assert "Converged: a fresh plan has no changes." in text, text

            info = _index_info(conn, pg_schema)
            assert info, "index ix_label not found after rebuild"
            assert info[0][0] == "gist"
            assert info[0][1] == x_schema
            assert info[0][2] == "gist_trgm_ops"

            code, text = _run(capsys, project_dir, "plan", "--detailed-exitcode")
            assert code == 0, text

            # --- duckdb target ---
            code, text = _run(capsys, project_dir, "plan", target="duck")
            assert code == 0, text
            warn_lines = [l for l in text.splitlines() if "warn" in l.lower()]
            ext_warnings = [
                l for l in warn_lines
                if "extension" in l.lower() and "postgres" in l.lower()
            ]
            assert ext_warnings, text
            idx_warnings = [
                l for l in warn_lines
                if l not in ext_warnings
                and "postgres" in l.lower()
                and ("ix_label" in l or "index" in l.lower())
            ]
            assert idx_warnings, text

            code, text = _run(capsys, project_dir, "apply", target="duck")
            assert code == 0, text

            duckdb = pytest.importorskip("duckdb")
            dconn = duckdb.connect(duck_path)
            try:
                rows = dconn.execute(
                    "SELECT index_name, is_unique, sql FROM duckdb_indexes() "
                    "WHERE lower(index_name) = 'ix_label'"
                ).fetchall()
            finally:
                dconn.close()
            assert rows, "duckdb index ix_label not created"
            assert not rows[0][1]
            sql = (rows[0][2] or "").lower()
            assert "gist" not in sql and "gin" not in sql.replace("begin", "")

            code, text = _run(
                capsys, project_dir, "plan", "--detailed-exitcode", target="duck"
            )
            assert code == 0, text
        finally:
            _execute(conn, "DROP EXTENSION IF EXISTS pg_trgm CASCADE")
            _execute(conn, 'DROP SCHEMA IF EXISTS "' + x_schema + '" CASCADE')
            _execute(conn, 'DROP SCHEMA IF EXISTS "' + pg_schema + '" CASCADE')
    finally:
        conn.close()