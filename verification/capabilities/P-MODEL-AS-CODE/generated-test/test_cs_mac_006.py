# hotdocs-criterion: sha256:f251a979579649e858a78928a25653128adcf6376760b51bdcf2f30867db5d1b
"""CS-MAC-006: a PostgreSQL extension in a schema that needs quotes, and an
index with a PostgreSQL access method and operator class from it.

Exercises the public `dmt` command line (dmt_cli.main) only.
"""

import importlib
import json
import os
import uuid

import pytest

import dmt_cli


CONVERGED = "Converged: a fresh plan has no changes."


# ---------------------------------------------------------------- helpers


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _pg_driver():
    for name in ("psycopg", "psycopg2"):
        try:
            return name, importlib.import_module(name)
        except Exception:
            continue
    return None, None


def _connect(dsn):
    name, mod = _pg_driver()
    if mod is None:
        pytest.skip("no PostgreSQL driver (psycopg or psycopg2) is installed")
    if name == "psycopg":
        return mod.connect(dsn, autocommit=True)
    conn = mod.connect(dsn)
    conn.autocommit = True
    return conn


def _dsn_with_dbname(dsn, dbname):
    name, mod = _pg_driver()
    if name == "psycopg":
        conninfo = importlib.import_module("psycopg.conninfo")
        return conninfo.make_conninfo(dsn, dbname=dbname)
    if name == "psycopg2":
        extensions = importlib.import_module("psycopg2.extensions")
        return extensions.make_dsn(dsn, dbname=dbname)
    raise AssertionError("no PostgreSQL driver")


def _query(dsn, sql, params=None):
    conn = _connect(dsn)
    try:
        cur = conn.cursor()
        cur.execute(sql, params)
        rows = cur.fetchall()
        cur.close()
        return rows
    finally:
        conn.close()


def _q(s):
    return '"' + s.replace('"', '""') + '"'


def run_dmt(capfd, args):
    capfd.readouterr()
    try:
        code = dmt_cli.main(list(args))
    except SystemExit as exc:  # pragma: no cover - defensive
        code = exc.code if isinstance(exc.code, int) else 1
    captured = capfd.readouterr()
    return code, captured.out + captured.err


def _y(value):
    # A JSON string is a valid YAML double-quoted scalar.
    return json.dumps(value)


def write_project(project_dir, ext_schema, pg_dsn, pg_schema, duck_path,
                  method, opclass):
    os.makedirs(os.path.join(project_dir, "models"), exist_ok=True)
    project_yml = (
        "name: cs_mac_006\n"
        "config-version: 1\n"
        "profile: cs_mac_006\n"
        "postgres:\n"
        "  extensions:\n"
        "    - name: pg_trgm\n"
        "      schema: " + _y(ext_schema) + "\n"
    )
    with open(os.path.join(project_dir, "dmt_project.yml"), "w") as fh:
        fh.write(project_yml)

    outputs = ""
    if pg_dsn is not None:
        outputs += (
            "    pg:\n"
            "      type: postgres\n"
            "      dsn: " + _y(pg_dsn) + "\n"
            "      schema: " + _y(pg_schema) + "\n"
        )
    outputs += (
        "    duck:\n"
        "      type: duckdb\n"
        "      path: " + _y(duck_path) + "\n"
        "      schema: main\n"
    )
    profiles_yml = (
        "cs_mac_006:\n"
        "  target: duck\n"
        "  outputs:\n" + outputs
    )
    with open(os.path.join(project_dir, "profiles.yml"), "w") as fh:
        fh.write(profiles_yml)
    write_model(project_dir, method, opclass)


def write_model(project_dir, method, opclass):
    model_yml = (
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
        "          method: " + _y(method) + "\n"
        "          opclass: [" + _y(opclass) + "]\n"
    )
    with open(os.path.join(project_dir, "models", "candidate.yml"), "w") as fh:
        fh.write(model_yml)


def common(project_dir, target):
    return ["--project-dir", project_dir, "--profiles-dir", project_dir,
            "--target", target]


@pytest.fixture
def clean_env(monkeypatch):
    monkeypatch.delenv("DMT_TARGET", raising=False)
    monkeypatch.delenv("DMT_PROFILES_DIR", raising=False)


@pytest.fixture
def scenario_database():
    admin_dsn = os.environ.get("DMT_TEST_POSTGRES_DSN")
    if not admin_dsn:
        pytest.skip("DMT_TEST_POSTGRES_DSN is not set")
    try:
        rows = _query(
            admin_dsn,
            "SELECT rolcreatedb OR rolsuper FROM pg_roles "
            "WHERE rolname = current_user",
        )
    except pytest.skip.Exception:
        raise
    except Exception as exc:
        pytest.skip("cannot connect to DMT_TEST_POSTGRES_DSN: " + str(exc))
    if not rows or not rows[0][0]:
        pytest.skip("the role cannot create databases")

    dbname = "dmt_cs_mac_006_" + uuid.uuid4().hex[:10]
    conn = _connect(admin_dsn)
    try:
        cur = conn.cursor()
        try:
            cur.execute("CREATE DATABASE " + _q(dbname))
        except Exception as exc:
            if "permission denied" in str(exc).lower():
                pytest.skip("the role cannot create databases")
            raise
        cur.close()
    finally:
        conn.close()

    try:
        yield _dsn_with_dbname(admin_dsn, dbname)
    finally:
        conn = _connect(admin_dsn)
        try:
            cur = conn.cursor()
            try:
                cur.execute("DROP DATABASE IF EXISTS " + _q(dbname)
                            + " WITH (FORCE)")
            except Exception:
                cur.execute(
                    "SELECT pg_terminate_backend(pid) FROM pg_stat_activity "
                    "WHERE datname = %s AND pid <> pg_backend_pid()",
                    (dbname,),
                )
                cur.execute("DROP DATABASE IF EXISTS " + _q(dbname))
            cur.close()
        finally:
            conn.close()


def _index_info(dsn, table_schema):
    rows = _query(
        dsn,
        "SELECT am.amname, pg_get_indexdef(i.indexrelid), opc.opcname, "
        "opcns.nspname "
        "FROM pg_index i "
        "JOIN pg_class c ON c.oid = i.indexrelid "
        "JOIN pg_namespace n ON n.oid = c.relnamespace "
        "JOIN pg_am am ON am.oid = c.relam "
        "JOIN pg_opclass opc ON opc.oid = i.indclass[0] "
        "JOIN pg_namespace opcns ON opcns.oid = opc.opcnamespace "
        "WHERE c.relname = 'ix_label' AND n.nspname = %s",
        (table_schema,),
    )
    assert len(rows) == 1, rows
    return rows[0]


# ------------------------------------------------------------------ tests


def test_cs_mac_006_postgres_extension_schema_and_index_opclass(
        tmp_path, capfd, monkeypatch, clean_env, scenario_database):
    suffix = uuid.uuid4().hex[:8]
    ext_schema = "Trgm Ext " + suffix
    pg_schema = "cs_mac_006_" + suffix
    project_dir = str(tmp_path / "proj")
    os.makedirs(project_dir)
    write_project(project_dir, ext_schema, scenario_database, pg_schema,
                  str(tmp_path / "duck.duckdb"), "gin", "gin_trgm_ops")
    monkeypatch.chdir(project_dir)
    pg = common(project_dir, "pg")

    # When "dmt apply" runs, then "dmt plan --detailed-exitcode"
    code, out = run_dmt(capfd, ["apply"] + pg)
    assert code == 0, out
    assert CONVERGED in out, out

    rows = _query(
        scenario_database,
        "SELECT n.nspname FROM pg_extension e "
        "JOIN pg_namespace n ON n.oid = e.extnamespace "
        "WHERE e.extname = 'pg_trgm'",
    )
    assert rows == [(ext_schema,)], rows

    amname, indexdef, opcname, opcns = _index_info(scenario_database,
                                                   pg_schema)
    assert amname == "gin", indexdef
    assert opcname == "gin_trgm_ops", indexdef
    assert opcns == ext_schema, indexdef
    assert _q(ext_schema) + ".gin_trgm_ops" in indexdef, indexdef

    code, out = run_dmt(capfd, ["plan"] + pg + ["--detailed-exitcode"])
    assert code == 0, out

    # When the index's postgres becomes {method: gist, opclass: [gist_trgm_ops]}
    write_model(project_dir, "gist", "gist_trgm_ops")
    code, out = run_dmt(capfd, ["plan"] + pg)
    assert code == 0, out
    low = out.lower()
    assert "ix_label" in low, out
    assert "drop" in low, out
    assert "create" in low, out
    assert "safe" in low, out
    plan_sql_path = os.path.join(project_dir, "target", "plan.sql")
    assert os.path.isfile(plan_sql_path)
    with open(plan_sql_path) as fh:
        plan_sql = fh.read().lower()
    assert "drop index" in plan_sql, plan_sql
    assert "create index" in plan_sql, plan_sql
    assert "gist" in plan_sql, plan_sql

    code, out = run_dmt(capfd, ["apply"] + pg)
    assert code == 0, out
    amname, indexdef, opcname, opcns = _index_info(scenario_database,
                                                   pg_schema)
    assert amname == "gist", indexdef
    assert opcname == "gist_trgm_ops", indexdef
    assert opcns == ext_schema, indexdef

    code, out = run_dmt(capfd, ["plan"] + pg + ["--detailed-exitcode"])
    assert code == 0, out


def test_cs_mac_006_duckdb_ignores_postgres_options(
        tmp_path, capfd, monkeypatch, clean_env):
    duckdb = pytest.importorskip("duckdb")
    suffix = uuid.uuid4().hex[:8]
    ext_schema = "Trgm Ext " + suffix
    project_dir = str(tmp_path / "proj")
    os.makedirs(project_dir)
    duck_path = str(tmp_path / "warehouse.duckdb")
    write_project(project_dir, ext_schema, None, None, duck_path,
                  "gin", "gin_trgm_ops")
    monkeypatch.chdir(project_dir)
    duck = common(project_dir, "duck")

    code, out = run_dmt(capfd, ["plan"] + duck)
    assert code == 0, out
    low = out.lower()
    assert "extension" in low, out
    assert "dmt_project.yml" in low, out
    assert "postgresql" in low, out
    assert "ix_label" in low, out
    assert "duckdb" in low, out

    code, out = run_dmt(capfd, ["apply"] + duck)
    assert code == 0, out

    conn = duckdb.connect(duck_path)
    try:
        rows = conn.execute(
            "SELECT index_name, sql FROM duckdb_indexes() "
            "WHERE lower(index_name) = 'ix_label'"
        ).fetchall()
    finally:
        conn.close()
    assert len(rows) == 1, rows
    sql = (rows[0][1] or "").lower()
    assert "gin" not in sql.replace("ix_label", ""), sql
    assert "trgm" not in sql, sql
    assert "using" not in sql, sql

    code, out = run_dmt(capfd, ["plan"] + duck + ["--detailed-exitcode"])
    assert code == 0, out