# hotdocs-criterion: sha256:a9e3d6f428183e1c9dc89b201f19afd9e9c0ed794ecdea6665b3398a686f854f
"""CS-MAC-006: PostgreSQL extensions in a quoted schema and index method/opclass
options, plus their portability warnings on duckdb.

Covers: P-MODEL-AS-CODE
"""

import os
import uuid
from pathlib import Path

import pytest

import compile_task  # noqa: F401  (component under test, loaded for side effects)
import dmt_cli


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def yq(text):
    """YAML single-quoted scalar."""
    return "'" + str(text).replace("'", "''") + "'"


# ---------------------------------------------------------------------------
# helpers
# ---------------------------------------------------------------------------


def run_dmt(capsys, argv):
    capsys.readouterr()
    try:
        code = dmt_cli.main(list(argv))
    except SystemExit as exc:  # argparse or explicit exit
        code = exc.code if isinstance(exc.code, int) else (0 if exc.code is None else 1)
    captured = capsys.readouterr()
    return code, captured.out + "\n" + captured.err


def common_args(project_dir, target):
    return [
        "--project-dir",
        str(project_dir),
        "--profiles-dir",
        str(project_dir),
        "--target",
        target,
    ]


def model_text(method, opclass):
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


def write_project(project_dir, ext_schema, outputs_text, default_target):
    project_dir = Path(project_dir)
    (project_dir / "models").mkdir(parents=True, exist_ok=True)
    (project_dir / "dmt_project.yml").write_text(
        "name: trgm_proj\n"
        "config-version: 1\n"
        "postgres:\n"
        "  extensions:\n"
        "    - name: pg_trgm\n"
        "      schema: " + yq(ext_schema) + "\n"
    )
    (project_dir / "profiles.yml").write_text(
        "trgm_proj:\n"
        "  target: " + default_target + "\n"
        "  outputs:\n" + outputs_text
    )
    (project_dir / "models" / "candidate.yml").write_text(model_text("gin", "gin_trgm_ops"))


# ---------------------------------------------------------------------------
# postgres connection helpers (psycopg 3)
# ---------------------------------------------------------------------------


def _psycopg():
    return pytest.importorskip("psycopg")


def pg_connect(dsn):
    psycopg = _psycopg()
    return psycopg.connect(dsn, autocommit=True)


def dsn_with_dbname(dsn, dbname):
    psycopg = _psycopg()
    return psycopg.conninfo.make_conninfo(dsn, dbname=dbname)


def pg_query(conn, sql, params=None):
    cur = conn.cursor()
    try:
        cur.execute(sql, params)
        try:
            return cur.fetchall()
        except Exception:
            return []
    finally:
        cur.close()


@pytest.fixture
def scenario_database():
    base_dsn = os.environ.get("DMT_TEST_POSTGRES_DSN")
    if not base_dsn:
        pytest.skip("DMT_TEST_POSTGRES_DSN is not set")
    _psycopg()
    import psycopg.conninfo  # noqa: F401
    admin = pg_connect(base_dsn)
    dbname = "dmt_cs_mac_006_" + uuid.uuid4().hex[:12]
    created = False
    try:
        rows = pg_query(
            admin,
            "select rolcreatedb or rolsuper from pg_roles where rolname = current_user",
        )
        if not rows or not rows[0][0]:
            pytest.skip("the DMT_TEST_POSTGRES_DSN role cannot create databases")
        try:
            pg_query(admin, 'CREATE DATABASE "' + dbname + '"')
            created = True
        except Exception as exc:  # permission or similar
            pytest.skip("cannot create a scenario database: " + str(exc))
        db_dsn = dsn_with_dbname(base_dsn, dbname)
        check = pg_connect(db_dsn)
        try:
            avail = pg_query(
                check, "select 1 from pg_available_extensions where name = 'pg_trgm'"
            )
        finally:
            check.close()
        if not avail:
            pytest.skip("pg_trgm is not available on the DMT_TEST_POSTGRES_DSN server")
        yield db_dsn
    finally:
        if created:
            try:
                pg_query(
                    admin,
                    "select pg_terminate_backend(pid) from pg_stat_activity "
                    "where datname = %s and pid <> pg_backend_pid()",
                    (dbname,),
                )
            except Exception:
                pass
            try:
                pg_query(admin, 'DROP DATABASE IF EXISTS "' + dbname + '" WITH (FORCE)')
            except Exception:
                try:
                    pg_query(admin, 'DROP DATABASE IF EXISTS "' + dbname + '"')
                except Exception:
                    pass
        admin.close()


def index_def(dsn, schema):
    conn = pg_connect(dsn)
    try:
        rows = pg_query(
            conn,
            "select indexdef from pg_indexes where schemaname = %s and indexname = 'ix_label'",
            (schema,),
        )
    finally:
        conn.close()
    assert len(rows) == 1, "expected exactly one index ix_label in " + schema + ", got " + repr(rows)
    return rows[0][0]


def lines_with(text, needle):
    return [ln for ln in text.splitlines() if needle.lower() in ln.lower()]


# ---------------------------------------------------------------------------
# PostgreSQL part
# ---------------------------------------------------------------------------


def test_cs_mac_006_postgres_extension_schema_and_index_opclass(tmp_path, capsys, scenario_database):
    db_dsn = scenario_database
    suffix = uuid.uuid4().hex[:8]
    ext_schema = "Trgm Ext " + suffix
    target_schema = "dmt_cs006_" + suffix
    project = tmp_path / "proj"
    outputs = (
        "    pg:\n"
        "      type: postgres\n"
        "      dsn: " + yq(db_dsn) + "\n"
        "      schema: " + target_schema + "\n"
    )
    write_project(project, ext_schema, outputs, "pg")
    args = common_args(project, "pg")

    # apply, then plan --detailed-exitcode
    code, out = run_dmt(capsys, ["apply"] + args)
    assert code == 0, out
    assert "Converged: a fresh plan has no changes." in out, out

    conn = pg_connect(db_dsn)
    try:
        rows = pg_query(
            conn,
            "select n.nspname from pg_extension e join pg_namespace n "
            "on n.oid = e.extnamespace where e.extname = 'pg_trgm'",
        )
    finally:
        conn.close()
    assert rows and rows[0][0] == ext_schema, rows

    idef = index_def(db_dsn, target_schema)
    assert "USING gin" in idef, idef
    assert '"' + ext_schema + '".gin_trgm_ops' in idef, idef

    code, out = run_dmt(capsys, ["plan", "--detailed-exitcode"] + args)
    assert code == 0, out

    # switch the index to gist
    (project / "models" / "candidate.yml").write_text(model_text("gist", "gist_trgm_ops"))
    code, out = run_dmt(capsys, ["plan"] + args)
    assert code == 0, out
    ix_lines = lines_with(out, "ix_label")
    assert ix_lines, out
    assert "safe" in out.lower(), out
    for ln in ix_lines:
        assert "destructive" not in ln.lower(), out
    plan_sql_path = project / "target" / "plan.sql"
    combined = out
    if plan_sql_path.is_file():
        combined = combined + "\n" + plan_sql_path.read_text()
    drop_lines = [ln for ln in lines_with(combined, "ix_label") if "drop" in ln.lower()]
    create_lines = [ln for ln in lines_with(combined, "ix_label") if "create" in ln.lower()]
    assert drop_lines, combined
    assert create_lines, combined

    code, out = run_dmt(capsys, ["apply"] + args)
    assert code == 0, out
    code, out = run_dmt(capsys, ["plan", "--detailed-exitcode"] + args)
    assert code == 0, out

    idef = index_def(db_dsn, target_schema)
    assert "USING gist" in idef, idef
    assert '"' + ext_schema + '".gist_trgm_ops' in idef, idef


# ---------------------------------------------------------------------------
# duckdb part
# ---------------------------------------------------------------------------


def test_cs_mac_006_duckdb_ignores_postgres_options(tmp_path, capsys):
    duckdb = pytest.importorskip("duckdb")
    suffix = uuid.uuid4().hex[:8]
    ext_schema = "Trgm Ext " + suffix
    project = tmp_path / "proj"
    db_path = tmp_path / "cs006.duckdb"
    outputs = (
        "    duck:\n"
        "      type: duckdb\n"
        "      path: " + yq(str(db_path)) + "\n"
        "      schema: main\n"
    )
    write_project(project, ext_schema, outputs, "duck")
    args = common_args(project, "duck")

    code, out = run_dmt(capsys, ["plan"] + args)
    assert code == 0, out
    low = out.lower()
    ext_warn = [
        ln for ln in out.splitlines()
        if "extensions" in ln.lower() and "postgresql" in ln.lower()
    ]
    assert ext_warn, out
    assert "dmt_project.yml" in low, out
    idx_warn = [
        ln for ln in out.splitlines()
        if "ix_label" in ln.lower() and "postgres" in ln.lower() and "duckdb" in ln.lower()
    ]
    assert idx_warn, out

    code, out = run_dmt(capsys, ["apply"] + args)
    assert code == 0, out

    con = duckdb.connect(str(db_path), read_only=True)
    try:
        rows = con.execute(
            "select index_name, table_name, sql from duckdb_indexes() where index_name = 'ix_label'"
        ).fetchall()
    finally:
        con.close()
    assert len(rows) == 1, rows
    assert rows[0][1] == "candidate", rows
    sql = (rows[0][2] or "").lower()
    assert "gin" not in sql and "gist" not in sql and "trgm" not in sql, sql

    code, out = run_dmt(capsys, ["plan", "--detailed-exitcode"] + args)
    assert code == 0, out