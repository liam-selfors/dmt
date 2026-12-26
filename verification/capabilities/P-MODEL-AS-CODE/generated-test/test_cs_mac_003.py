# hotdocs-criterion: sha256:f84e245d3834ef738a33cb9e46f7e762fd3043d6711a98bf57caadea7284580b
import os
import subprocess
import sys
import uuid
from decimal import Decimal
from pathlib import Path

import pytest

import compile_task
import dependency_graph
import dmt_cli
import dmt_init
import manifest_types
import model_compiler
import model_file_loader
import model_schema
import package_manager
import project_config
import selector_engine
import state_compare
import type_system


CONVERGED = "Converged: a fresh plan has no changes."


def _run_dmt(project_dir, args, env):
    code = (
        "import sys\n"
        "import dmt_cli\n"
        "sys.exit(dmt_cli.main(sys.argv[1:]))\n"
    )
    cmd = [sys.executable, "-c", code] + list(args)
    proc = subprocess.run(
        cmd,
        cwd=str(project_dir),
        env=env,
        capture_output=True,
        text=True,
        timeout=600,
    )
    return proc


def _subprocess_env():
    env = dict(os.environ)
    env.pop("DMT_PROFILES_DIR", None)
    env.pop("DMT_TARGET", None)
    paths = [p for p in sys.path if p]
    existing = env.get("PYTHONPATH")
    if existing:
        paths.append(existing)
    env["PYTHONPATH"] = os.pathsep.join(paths)
    return env


def _write_project(project_dir, adapter, duckdb_path=None, pg_schema=None):
    project_dir.mkdir(parents=True, exist_ok=True)
    (project_dir / "dmt_project.yml").write_text(
        "name: shop\n" + "config-version: 1\n"
    )
    if adapter == "duckdb":
        profiles = (
            "shop:\n"
            "  target: dev\n"
            "  outputs:\n"
            "    dev:\n"
            "      type: duckdb\n"
            "      path: " + repr(str(duckdb_path)) + "\n"
            "      schema: main\n"
        )
        token_default = "{sql: \"uuid()\"}"
    else:
        profiles = (
            "shop:\n"
            "  target: dev\n"
            "  outputs:\n"
            "    dev:\n"
            "      type: postgres\n"
            "      dsn: \"{{ env_var('DMT_TEST_POSTGRES_DSN') }}\"\n"
            "      schema: " + repr(pg_schema) + "\n"
        )
        token_default = "{sql: \"gen_random_uuid()\"}"
    (project_dir / "profiles.yml").write_text(profiles)
    models = project_dir / "models"
    models.mkdir(exist_ok=True)
    model = (
        "version: 1\n"
        "entities:\n"
        "  - name: item\n"
        "    columns:\n"
        "      - name: id\n"
        "        type: bigint\n"
        "        primary_key: true\n"
        "      - name: qty\n"
        "        type: integer\n"
        "        default: 0\n"
        "      - name: rate\n"
        "        type: decimal(5,2)\n"
        "        default: 0.10\n"
        "      - name: active\n"
        "        type: boolean\n"
        "        default: false\n"
        "      - name: token\n"
        "        type: uuid\n"
        "        default: " + token_default + "\n"
    )
    (models / "item.yml").write_text(model)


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


def _common_args(project_dir):
    return [
        "--project-dir",
        str(project_dir),
        "--profiles-dir",
        str(project_dir),
        "--target",
        "dev",
    ]


@pytest.mark.parametrize("adapter", ["duckdb", "postgres"])
def test_cs_mac_003_unquoted_defaults_converge(tmp_path, adapter):
    env = _subprocess_env()
    project_dir = tmp_path / "proj"
    pg_schema = None
    duckdb_path = None
    dsn = None

    if adapter == "duckdb":
        try:
            import duckdb  # noqa: F401
        except ImportError:
            pytest.skip("duckdb is not installed")
        duckdb_path = tmp_path / "shop.duckdb"
    else:
        dsn = os.environ.get("DMT_TEST_POSTGRES_DSN")
        if not dsn:
            pytest.skip("DMT_TEST_POSTGRES_DSN is not set")
        pg_schema = "dmt_mac003_" + uuid.uuid4().hex[:12]
        # Make sure a driver exists before running anything.
        _pg_connect(dsn).close()

    _write_project(project_dir, adapter, duckdb_path=duckdb_path, pg_schema=pg_schema)

    try:
        apply_proc = _run_dmt(project_dir, ["apply"] + _common_args(project_dir), env)
        apply_out = apply_proc.stdout + apply_proc.stderr
        assert apply_proc.returncode == 0, apply_out
        assert CONVERGED in apply_out, apply_out

        plan_proc = _run_dmt(
            project_dir,
            ["plan", "--detailed-exitcode"] + _common_args(project_dir),
            env,
        )
        plan_out = plan_proc.stdout + plan_proc.stderr
        assert plan_proc.returncode == 0, plan_out

        if adapter == "duckdb":
            import duckdb

            con = duckdb.connect(str(duckdb_path))
            try:
                con.execute("INSERT INTO main.item (id) VALUES (1)")
                row = con.execute(
                    "SELECT qty, rate, active, token FROM main.item WHERE id = 1"
                ).fetchone()
            finally:
                con.close()
        else:
            conn = _pg_connect(dsn)
            try:
                cur = conn.cursor()
                cur.execute("INSERT INTO " + pg_schema + ".item (id) VALUES (1)")
                cur.execute(
                    "SELECT qty, rate, active, token FROM "
                    + pg_schema
                    + ".item WHERE id = 1"
                )
                row = cur.fetchone()
                cur.close()
            finally:
                conn.close()

        assert row is not None
        qty, rate, active, token = row
        assert qty == 0
        assert Decimal(str(rate)) == Decimal("0.10")
        assert active is False or active == False  # noqa: E712
        assert active is not None
        assert token is not None
    finally:
        if adapter == "postgres" and pg_schema is not None:
            try:
                conn = _pg_connect(dsn)
                try:
                    cur = conn.cursor()
                    cur.execute("DROP SCHEMA IF EXISTS " + pg_schema + " CASCADE")
                    cur.close()
                finally:
                    conn.close()
            except Exception:
                pass