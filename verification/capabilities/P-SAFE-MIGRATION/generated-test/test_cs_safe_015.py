# hotdocs-criterion: sha256:cefa19d8a986a8a73a174576ce14ff67ab92f7d8d06bda66adcf8d5aef54545c
"""CS-SAFE-015: a target schema written without quotes folds to lower case on
PostgreSQL (D19), while a schema whose name needs quoting is used as written."""

import json
import os
import uuid
from pathlib import Path

import pytest

import deploy_task


DSN_VAR = "DMT_TEST_POSTGRES_DSN"


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _psycopg():
    return pytest.importorskip("psycopg")


def _quote_ident(name):
    return '"' + name.replace('"', '""') + '"'


def _drop_database(psycopg, server_dsn, dbname):
    try:
        admin = psycopg.connect(server_dsn, autocommit=True)
    except Exception:
        return
    try:
        try:
            admin.execute(
                "DROP DATABASE IF EXISTS " + _quote_ident(dbname) + " WITH (FORCE)"
            )
        except Exception:
            try:
                admin.execute(
                    "SELECT pg_terminate_backend(pid) FROM pg_stat_activity "
                    "WHERE datname = %s AND pid <> pg_backend_pid()",
                    [dbname],
                )
            except Exception:
                pass
            admin.execute("DROP DATABASE IF EXISTS " + _quote_ident(dbname))
    finally:
        admin.close()


@pytest.fixture
def scenario_database():
    server_dsn = os.environ.get(DSN_VAR)
    if not server_dsn:
        pytest.skip(DSN_VAR + " is not set")
    psycopg = _psycopg()
    from psycopg import conninfo as pg_conninfo

    dbname = "dmt_cs_safe_015_" + uuid.uuid4().hex[:12]
    try:
        admin = psycopg.connect(server_dsn, autocommit=True)
    except Exception as exc:
        pytest.skip("cannot connect to " + DSN_VAR + ": " + str(exc))
    created = False
    try:
        try:
            admin.execute("CREATE DATABASE " + _quote_ident(dbname))
            created = True
        except psycopg.errors.InsufficientPrivilege as exc:
            pytest.skip("the role cannot create databases: " + str(exc))
    finally:
        admin.close()

    try:
        db_dsn = pg_conninfo.make_conninfo(server_dsn, dbname=dbname)
        with psycopg.connect(db_dsn, autocommit=True) as conn:
            conn.execute('CREATE SCHEMA "Sales"')
            conn.execute('CREATE SCHEMA "My Sales"')
        yield db_dsn
    finally:
        if created:
            _drop_database(psycopg, server_dsn, dbname)


def _write_project(project_dir, dsn, schema):
    project_dir = Path(project_dir)
    (project_dir / "models").mkdir(parents=True, exist_ok=True)
    (project_dir / "dmt_project.yml").write_text(
        "name: shop\nconfig-version: 1\n"
    )
    (project_dir / "models" / "customer.yml").write_text(
        "version: 1\n"
        "entities:\n"
        "  - name: customer\n"
        "    columns:\n"
        "      - name: id\n"
        "        type: bigint\n"
        "        primary_key: true\n"
    )
    _write_profiles(project_dir, dsn, schema)


def _write_profiles(project_dir, dsn, schema):
    # JSON strings are valid YAML double-quoted scalars.
    (Path(project_dir) / "profiles.yml").write_text(
        "shop:\n"
        "  target: dev\n"
        "  outputs:\n"
        "    dev:\n"
        "      type: postgres\n"
        "      dsn: " + json.dumps(dsn) + "\n"
        "      schema: " + json.dumps(schema) + "\n"
    )


def _run(capfd, project_dir, verb, *args):
    capfd.readouterr()
    argv = [verb] + list(args) + [
        "--project-dir", str(project_dir),
        "--profiles-dir", str(project_dir),
    ]
    code = deploy_task.main(argv)
    out = capfd.readouterr()
    return code, out.out + out.err


def _plan_steps(project_dir):
    path = Path(project_dir) / "target" / "plan.json"
    assert path.is_file(), "dmt plan did not write target/plan.json"
    data = json.loads(path.read_text())
    return field(data, "steps")


def _has_create_schema(steps, output):
    return any(field(s, "kind") == "create_schema" for s in steps)


def _tables_in(dsn, schema):
    psycopg = _psycopg()
    with psycopg.connect(dsn, autocommit=True) as conn:
        rows = conn.execute(
            "SELECT c.relname FROM pg_class c "
            "JOIN pg_namespace n ON n.oid = c.relnamespace "
            "WHERE n.nspname = %s AND c.relkind IN ('r', 'p')",
            [schema],
        ).fetchall()
    return {r[0] for r in rows}


def _objects_in(dsn, schema):
    psycopg = _psycopg()
    with psycopg.connect(dsn, autocommit=True) as conn:
        rows = conn.execute(
            "SELECT c.relname FROM pg_class c "
            "JOIN pg_namespace n ON n.oid = c.relnamespace "
            "WHERE n.nspname = %s",
            [schema],
        ).fetchall()
    return {r[0] for r in rows}


def _schema_exists(dsn, schema):
    psycopg = _psycopg()
    with psycopg.connect(dsn, autocommit=True) as conn:
        rows = conn.execute(
            "SELECT 1 FROM pg_namespace WHERE nspname = %s", [schema]
        ).fetchall()
    return bool(rows)


def test_cs_safe_015_schema_case_folding_and_quoted_schema(
    scenario_database, tmp_path, capfd
):
    dsn = scenario_database
    project_dir = tmp_path / "project"
    _write_project(project_dir, dsn, "Sales")

    # --- First part: schema Sales (unquoted, folds to sales) ---
    plan_json = project_dir / "target" / "plan.json"
    if plan_json.exists():
        plan_json.unlink()
    plan_code, plan_out = _run(capfd, project_dir, "plan")
    steps = _plan_steps(project_dir)
    assert _has_create_schema(steps, plan_out), (
        "expected a create schema step; plan exit "
        + repr(plan_code) + ", output:\n" + plan_out
    )

    apply_code, apply_out = _run(capfd, project_dir, "apply")
    assert apply_code == 0, apply_out
    assert "Converged" in apply_out, apply_out

    assert _schema_exists(dsn, "sales"), "schema sales was not created"
    sales_tables = _tables_in(dsn, "sales")
    assert "customer" in sales_tables, sales_tables
    assert "dmt_audit" in sales_tables, sales_tables

    assert _objects_in(dsn, "Sales") == set(), (
        'schema "Sales" is not empty: ' + repr(_objects_in(dsn, "Sales"))
    )

    detail_code, detail_out = _run(
        capfd, project_dir, "plan", "--detailed-exitcode"
    )
    assert detail_code == 0, detail_out

    # --- Second part: schema "My Sales" (needs quoting, used as written) ---
    _write_profiles(project_dir, dsn, "My Sales")
    if plan_json.exists():
        plan_json.unlink()
    plan_code2, plan_out2 = _run(capfd, project_dir, "plan")
    steps2 = _plan_steps(project_dir)
    assert not _has_create_schema(steps2, plan_out2), (
        "unexpected create schema step; plan exit "
        + repr(plan_code2) + ", output:\n" + plan_out2
    )

    apply_code2, apply_out2 = _run(capfd, project_dir, "apply")
    assert apply_code2 == 0, apply_out2
    assert "Converged" in apply_out2, apply_out2

    my_sales_tables = _tables_in(dsn, "My Sales")
    assert "customer" in my_sales_tables, my_sales_tables
    assert "dmt_audit" in my_sales_tables, my_sales_tables

    detail_code2, detail_out2 = _run(
        capfd, project_dir, "plan", "--detailed-exitcode"
    )
    assert detail_code2 == 0, detail_out2