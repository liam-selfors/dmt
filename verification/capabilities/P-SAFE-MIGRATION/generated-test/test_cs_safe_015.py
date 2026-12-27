# hotdocs-criterion: sha256:737ff8283334a6456e98407339d51016d4b90ea7bcf7d74150099d6f9cac1ea8
"""CS-SAFE-015: a postgres schema exists only under its stored name (D19).

An unquoted-style target schema "Sales" is stored as sales (so the plan
creates sales and leaves the pre-existing "Sales" empty), while a schema
name that needs quoting, "My Sales", is used as-is and not re-created.
"""

import json
import os
import uuid
from pathlib import Path

import pytest

import catalog_introspector  # noqa: F401
import conformance_task  # noqa: F401
import connectors  # noqa: F401
import dependency_graph  # noqa: F401
import deploy_executor  # noqa: F401
import deploy_task
import dialect_bigquery  # noqa: F401
import dialect_databricks  # noqa: F401
import dialect_duckdb  # noqa: F401
import dialect_oracle  # noqa: F401
import dialect_postgres  # noqa: F401
import dialect_redshift  # noqa: F401
import dialect_snowflake  # noqa: F401
import dialect_tsql  # noqa: F401
import diff_engine  # noqa: F401
import migration_planner  # noqa: F401
import type_system  # noqa: F401


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _quote_ident(name):
    return '"' + name.replace('"', '""') + '"'


def _write_project(project_dir, dsn, schema):
    project_dir.mkdir(parents=True, exist_ok=True)
    (project_dir / "dmt_project.yml").write_text(
        "name: shop\n" + "config-version: 1\n"
    )
    (project_dir / "profiles.yml").write_text(
        "shop:\n"
        + "  target: dev\n"
        + "  outputs:\n"
        + "    dev:\n"
        + "      type: postgres\n"
        + "      dsn: " + json.dumps(dsn) + "\n"
        + "      schema: " + json.dumps(schema) + "\n"
    )
    models = project_dir / "models"
    models.mkdir(exist_ok=True)
    (models / "customer.yml").write_text(
        "version: 1\n"
        + "entities:\n"
        + "  - name: customer\n"
        + "    columns:\n"
        + "      - name: id\n"
        + "        type: bigint\n"
        + "        primary_key: true\n"
    )


def _run(capsys, project_dir, *args):
    capsys.readouterr()
    argv = list(args) + [
        "--project-dir", str(project_dir),
        "--profiles-dir", str(project_dir),
    ]
    code = deploy_task.main(argv)
    out = capsys.readouterr()
    return code, out.out + out.err


def _plan_steps(project_dir):
    path = project_dir / "target" / "plan.json"
    assert path.is_file(), "dmt plan did not write target/plan.json"
    data = json.loads(path.read_text())
    return data.get("steps", [])


def _has_create_schema(steps, output):
    for step in steps:
        if field(step, "kind") == "create_schema":
            return True
    return False


def _tables(conn, schema):
    with conn.cursor() as cur:
        cur.execute(
            "SELECT table_name FROM information_schema.tables "
            "WHERE table_schema = %s",
            (schema,),
        )
        return {row[0] for row in cur.fetchall()}


def _schema_exists(conn, schema):
    with conn.cursor() as cur:
        cur.execute("SELECT 1 FROM pg_namespace WHERE nspname = %s", (schema,))
        return cur.fetchone() is not None


def _drop_database(admin, dbname):
    with admin.cursor() as cur:
        try:
            cur.execute("DROP DATABASE IF EXISTS " + _quote_ident(dbname) + " WITH (FORCE)")
            return
        except Exception:
            pass
        cur.execute(
            "SELECT pg_terminate_backend(pid) FROM pg_stat_activity "
            "WHERE datname = %s AND pid <> pg_backend_pid()",
            (dbname,),
        )
        cur.execute("DROP DATABASE IF EXISTS " + _quote_ident(dbname))


def test_cs_safe_015_schema_exists_only_under_its_stored_name(tmp_path, capsys):
    base_dsn = os.environ.get("DMT_TEST_POSTGRES_DSN")
    if not base_dsn:
        pytest.skip("DMT_TEST_POSTGRES_DSN is not set")
    psycopg = pytest.importorskip("psycopg")
    from psycopg.conninfo import make_conninfo

    dbname = "dmt_cs_safe_015_" + uuid.uuid4().hex[:12]

    try:
        admin = psycopg.connect(base_dsn, autocommit=True)
    except Exception as exc:  # pragma: no cover - environment dependent
        pytest.skip("cannot connect to DMT_TEST_POSTGRES_DSN: " + str(exc))

    try:
        try:
            with admin.cursor() as cur:
                cur.execute("CREATE DATABASE " + _quote_ident(dbname))
        except psycopg.errors.InsufficientPrivilege as exc:
            pytest.skip("role cannot create databases: " + str(exc))

        try:
            db_dsn = make_conninfo(base_dsn, dbname=dbname)
            db = psycopg.connect(db_dsn, autocommit=True)
            try:
                with db.cursor() as cur:
                    cur.execute('CREATE SCHEMA "Sales"')
                    cur.execute('CREATE SCHEMA "My Sales"')

                # ---- Part 1: target schema Sales (stored as sales) ----
                project1 = tmp_path / "project1"
                _write_project(project1, db_dsn, "Sales")

                code, plan_out = _run(capsys, project1, "plan")
                assert code == 0, plan_out
                steps = _plan_steps(project1)
                assert _has_create_schema(steps, plan_out), (
                    "expected a create schema step:\n" + plan_out
                )

                code, apply_out = _run(capsys, project1, "apply")
                assert code == 0, apply_out
                assert "Converged" in apply_out, apply_out

                assert _schema_exists(db, "sales")
                sales_tables = _tables(db, "sales")
                assert "customer" in sales_tables, sales_tables
                assert "dmt_audit" in sales_tables, sales_tables
                assert _tables(db, "Sales") == set(), _tables(db, "Sales")

                code, plan2_out = _run(capsys, project1, "plan", "--detailed-exitcode")
                assert code == 0, plan2_out

                # ---- Part 2: target schema "My Sales" (already exists) ----
                project2 = tmp_path / "project2"
                _write_project(project2, db_dsn, "My Sales")

                code, plan_out = _run(capsys, project2, "plan")
                assert code == 0, plan_out
                steps = _plan_steps(project2)
                assert not _has_create_schema(steps, plan_out), (
                    "expected no create schema step:\n" + plan_out
                )

                code, apply_out = _run(capsys, project2, "apply")
                assert code == 0, apply_out
                assert "Converged" in apply_out, apply_out

                my_tables = _tables(db, "My Sales")
                assert "customer" in my_tables, my_tables
                assert "dmt_audit" in my_tables, my_tables

                code, plan2_out = _run(capsys, project2, "plan", "--detailed-exitcode")
                assert code == 0, plan2_out
            finally:
                db.close()
        finally:
            _drop_database(admin, dbname)
    finally:
        admin.close()