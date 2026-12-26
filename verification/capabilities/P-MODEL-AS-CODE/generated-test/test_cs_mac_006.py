# hotdocs-criterion: sha256:509d86dd6b3926fab4abb70636a7fbe9e3e0a9fe3df93294e5cbcc3b4ad2b635
"""CS-MAC-006: PostgreSQL extensions in a quoted schema and index methods/opclasses."""

import json
import os
import uuid

import pytest

import dmt_cli


CONVERGED = "Converged: a fresh plan has no changes."


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _pg_connect(dsn):
    try:
        import psycopg  # noqa: F401

        conn = psycopg.connect(dsn, autocommit=True)
        return conn
    except ImportError:
        pass
    try:
        import psycopg2

        conn = psycopg2.connect(dsn)
        conn.autocommit = True
        return conn
    except ImportError:
        pytest.skip("no PostgreSQL driver (psycopg or psycopg2) installed")


def _query(conn, sql, params=None):
    cur = conn.cursor()
    try:
        cur.execute(sql, params or ())
        try:
            return cur.fetchall()
        except Exception:
            return []
    finally:
        cur.close()


def _exec(conn, sql, params=None):
    cur = conn.cursor()
    try:
        cur.execute(sql, params or ())
    finally:
        cur.close()


def _qident(name):
    return '"' + name.replace('"', '""') + '"'


def _model_text(method, opclass):
    return (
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


def _run(capfd, project_dir, argv):
    capfd.readouterr()
    rc = dmt_cli.main(
        [argv[0], "--project-dir", str(project_dir), "--profiles-dir", str(project_dir)]
        + list(argv[1:])
    )
    captured = capfd.readouterr()
    return rc, captured.out + captured.err


def _index_info(conn, schema):
    rows = _query(
        conn,
        "select am.amname, opcn.nspname, opc.opcname "
        "from pg_index i "
        "join pg_class c on c.oid = i.indexrelid "
        "join pg_namespace cn on cn.oid = c.relnamespace "
        "join pg_am am on am.oid = c.relam "
        "join pg_opclass opc on opc.oid = i.indclass[0] "
        "join pg_namespace opcn on opcn.oid = opc.opcnamespace "
        "where c.relname = 'ix_label' and cn.nspname = %s",
        (schema,),
    )
    return rows


def test_cs_mac_006_pg_trgm_extension_in_quoted_schema(tmp_path, capfd):
    dsn = os.environ.get("DMT_TEST_POSTGRES_DSN")
    if not dsn:
        pytest.skip("DMT_TEST_POSTGRES_DSN is not set")

    conn = _pg_connect(dsn)
    try:
        if _query(conn, "select 1 from pg_extension where extname = 'pg_trgm'"):
            pytest.skip("pg_trgm is already installed")
        if not _query(
            conn, "select 1 from pg_available_extensions where name = 'pg_trgm'"
        ):
            pytest.skip("pg_trgm is not available on this server")

        suffix = uuid.uuid4().hex[:10]
        target_schema = "dmt_cs_mac_006_" + suffix
        ext_schema = "Trgm Ext " + suffix

        project_dir = tmp_path / "proj"
        (project_dir / "models").mkdir(parents=True)
        duck_path = str(tmp_path / "cs_mac_006.duckdb")

        (project_dir / "dmt_project.yml").write_text(
            "name: cs_mac_006\n"
            "config-version: 1\n"
            "postgres:\n"
            "  extensions:\n"
            "    - name: pg_trgm\n"
            "      schema: " + json.dumps(ext_schema) + "\n"
        )
        (project_dir / "profiles.yml").write_text(
            "cs_mac_006:\n"
            "  target: pg\n"
            "  outputs:\n"
            "    pg:\n"
            "      type: postgres\n"
            "      dsn: " + json.dumps(dsn) + "\n"
            "      schema: " + json.dumps(target_schema) + "\n"
            "    duck:\n"
            "      type: duckdb\n"
            "      path: " + json.dumps(duck_path) + "\n"
            "      schema: main\n"
        )
        model_path = project_dir / "models" / "candidate.yml"
        model_path.write_text(_model_text("gin", "gin_trgm_ops"))

        try:
            # --- first apply with gin / gin_trgm_ops ---
            rc, out = _run(capfd, project_dir, ["apply", "--target", "pg"])
            assert rc == 0, out
            assert CONVERGED in out, out

            rc, out = _run(
                capfd, project_dir, ["plan", "--target", "pg", "--detailed-exitcode"]
            )
            assert rc == 0, out

            ext_rows = _query(
                conn,
                "select n.nspname from pg_extension e "
                "join pg_namespace n on n.oid = e.extnamespace "
                "where e.extname = 'pg_trgm'",
            )
            assert ext_rows, "pg_trgm is not installed"
            assert ext_rows[0][0] == ext_schema

            info = _index_info(conn, target_schema)
            assert len(info) == 1, info
            amname, opc_schema, opc_name = info[0]
            assert amname == "gin"
            assert opc_schema == ext_schema
            assert opc_name == "gin_trgm_ops"

            # --- change to gist / gist_trgm_ops ---
            model_path.write_text(_model_text("gist", "gist_trgm_ops"))
            rc, out = _run(capfd, project_dir, ["plan", "--target", "pg"])
            assert rc == 0, out
            ix_lines = [ln.lower() for ln in out.splitlines() if "ix_label" in ln]
            assert ix_lines, out
            assert any("drop" in ln for ln in ix_lines), out
            assert any("create" in ln for ln in ix_lines), out
            assert "safe" in out.lower(), out
            assert not any("destructive" in ln for ln in ix_lines), out

            rc, out = _run(capfd, project_dir, ["apply", "--target", "pg"])
            assert rc == 0, out
            rc, out = _run(
                capfd, project_dir, ["plan", "--target", "pg", "--detailed-exitcode"]
            )
            assert rc == 0, out

            info = _index_info(conn, target_schema)
            assert len(info) == 1, info
            assert info[0][0] == "gist"
            assert info[0][1] == ext_schema
            assert info[0][2] == "gist_trgm_ops"
        finally:
            for stmt in (
                "drop extension if exists pg_trgm cascade",
                "drop schema if exists " + _qident(ext_schema) + " cascade",
                "drop schema if exists " + _qident(target_schema) + " cascade",
            ):
                try:
                    _exec(conn, stmt)
                except Exception:
                    pass
    finally:
        conn.close()

    # --- duckdb target ---
    try:
        import duckdb
    except ImportError:
        pytest.skip("duckdb is not installed")

    rc, out = _run(capfd, project_dir, ["plan", "--target", "duck"])
    low = out.lower()
    assert "extensions" in low, out
    assert "postgresql" in low, out
    ix_lines = [ln.lower() for ln in out.splitlines() if "ix_label" in ln]
    assert any("postgres" in ln and "duckdb" in ln for ln in ix_lines) or (
        "ix_label" in low and "duckdb" in low and "postgres" in low
    ), out

    rc, out = _run(capfd, project_dir, ["apply", "--target", "duck"])
    assert rc == 0, out

    dconn = duckdb.connect(duck_path)
    try:
        rows = dconn.execute(
            "select index_name, sql from duckdb_indexes() where index_name = 'ix_label'"
        ).fetchall()
    finally:
        dconn.close()
    assert len(rows) == 1, rows
    sql = (rows[0][1] or "").lower()
    assert "gist" not in sql and "gin" not in sql and "trgm" not in sql, sql

    rc, out = _run(
        capfd, project_dir, ["plan", "--target", "duck", "--detailed-exitcode"]
    )
    assert rc == 0, out