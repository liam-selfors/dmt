# hotdocs-criterion: sha256:a1cd1a70f83b25fb10455cd8e04f7fde54e3e993cfeadb53420c12a1b7d1f6bb
"""CS-MAC-005: unquoted numeric defaults survive apply and converge, and a
leading-zero number is refused at compile time with E215."""

import os
import re
import uuid
from decimal import Decimal

import pytest

import compile_task  # noqa: F401
import dependency_graph  # noqa: F401
import dmt_cli
import dmt_init  # noqa: F401
import manifest_types  # noqa: F401
import model_compiler  # noqa: F401
import model_file_loader  # noqa: F401
import model_schema  # noqa: F401
import package_manager  # noqa: F401
import project_config  # noqa: F401
import selector_engine  # noqa: F401
import state_compare  # noqa: F401
import type_system  # noqa: F401


PROJECT_NAME = "num_proj"

F_TEXT = "99999999999999999999999999999999999999"
G_TEXT = "-9999999999999999999999999999.0000000001"


def model_text(c_default):
    return (
        "version: 1\n"
        "entities:\n"
        "  - name: num_t\n"
        "    columns:\n"
        "      - name: id\n"
        "        type: bigint\n"
        "        primary_key: true\n"
        "      - name: a\n"
        "        type: integer\n"
        "        default: 0\n"
        "      - name: b\n"
        "        type: integer\n"
        "        default: -3\n"
        "      - name: c\n"
        "        type: decimal(5,2)\n"
        "        default: " + c_default + "\n"
        "      - name: d\n"
        "        type: float64\n"
        "        default: 1e-7\n"
        "      - name: e\n"
        "        type: float64\n"
        "        default: 1E+3\n"
        "      - name: f\n"
        "        type: decimal(38,0)\n"
        "        default: " + F_TEXT + "\n"
        "      - name: g\n"
        "        type: decimal(38,10)\n"
        "        default: " + G_TEXT + "\n"
        "      - name: h\n"
        "        type: string\n"
        "        default: null\n"
    )


def pg_module():
    try:
        import psycopg  # type: ignore

        return "psycopg", psycopg
    except ImportError:
        pass
    try:
        import psycopg2  # type: ignore

        return "psycopg2", psycopg2
    except ImportError:
        return None, None


def pg_connect(dsn):
    kind, mod = pg_module()
    conn = mod.connect(dsn)
    conn.autocommit = True
    return conn


def pg_exec(dsn, sql, fetch=False):
    conn = pg_connect(dsn)
    try:
        cur = conn.cursor()
        cur.execute(sql)
        rows = cur.fetchall() if fetch else None
        cur.close()
        return rows
    finally:
        conn.close()


def run_dmt(capfd, argv):
    capfd.readouterr()
    try:
        code = dmt_cli.main(list(argv))
    except SystemExit as exc:  # pragma: no cover - defensive
        code = exc.code
    captured = capfd.readouterr()
    return code, captured.out + captured.err


def write_project(project_dir, profile_output_lines):
    with open(os.path.join(project_dir, "dmt_project.yml"), "w") as fh:
        fh.write("name: " + PROJECT_NAME + "\n" + "config-version: 1\n")
    with open(os.path.join(project_dir, "profiles.yml"), "w") as fh:
        fh.write(
            PROJECT_NAME + ":\n"
            "  target: dev\n"
            "  outputs:\n"
            "    dev:\n" + "".join("      " + line + "\n" for line in profile_output_lines)
        )
    os.makedirs(os.path.join(project_dir, "models"), exist_ok=True)


def write_model(project_dir, c_default):
    with open(os.path.join(project_dir, "models", "num.yml"), "w") as fh:
        fh.write(model_text(c_default))


def common_args(project_dir):
    return ["--project-dir", project_dir, "--profiles-dir", project_dir]


def check_row(row):
    a, b, c, d, e, f, g, h = row
    assert a == 0
    assert b == -3
    assert Decimal(str(c)) == Decimal("1.50")
    assert float(d) == float("1e-7")
    assert float(e) == 1000.0
    assert Decimal(str(f)) == Decimal(F_TEXT)
    assert Decimal(str(g)) == Decimal(G_TEXT)
    assert h is None


SELECT_COLS = "a, b, c, d, e, f, g, h"


@pytest.mark.parametrize("adapter", ["duckdb", "postgres"])
def test_cs_mac_005_numeric_defaults(adapter, tmp_path, capfd, monkeypatch):
    monkeypatch.delenv("DMT_TARGET", raising=False)
    monkeypatch.delenv("DMT_PROFILES_DIR", raising=False)

    project_dir = str(tmp_path / "proj")
    os.makedirs(project_dir)

    schema = None
    dsn = None
    if adapter == "duckdb":
        duckdb = pytest.importorskip("duckdb")
        db_path = str(tmp_path / "num.duckdb")
        write_project(
            project_dir,
            ["type: duckdb", "path: " + repr(db_path), "schema: main"],
        )
    else:
        dsn = os.environ.get("DMT_TEST_POSTGRES_DSN")
        if not dsn:
            pytest.skip("DMT_TEST_POSTGRES_DSN is not set")
        if pg_module()[1] is None:
            pytest.skip("no PostgreSQL driver installed")
        schema = "dmt_cs_mac_005_" + uuid.uuid4().hex[:12]
        write_project(
            project_dir,
            [
                "type: postgres",
                "dsn: \"{{ env_var('DMT_TEST_POSTGRES_DSN') }}\"",
                "schema: " + repr(schema),
            ],
        )
        pg_exec(dsn, 'create schema "' + schema + '"')

    try:
        write_model(project_dir, "1.50")

        code, out = run_dmt(capfd, ["apply"] + common_args(project_dir))
        assert code == 0, out
        assert "Converged: a fresh plan has no changes." in out, out

        code, out = run_dmt(
            capfd, ["plan"] + common_args(project_dir) + ["--detailed-exitcode"]
        )
        assert code == 0, out

        if adapter == "duckdb":
            con = duckdb.connect(db_path)
            try:
                con.execute("insert into main.num_t (id) values (1)")
                row = con.execute(
                    "select " + SELECT_COLS + " from main.num_t where id = 1"
                ).fetchone()
            finally:
                con.close()
        else:
            pg_exec(dsn, 'insert into "' + schema + '".num_t (id) values (1)')
            rows = pg_exec(
                dsn,
                "select " + SELECT_COLS + ' from "' + schema + '".num_t where id = 1',
                fetch=True,
            )
            assert len(rows) == 1
            row = rows[0]
        check_row(tuple(row))

        # c's default written with a leading zero is refused at compile.
        write_model(project_dir, "010")
        code, out = run_dmt(capfd, ["compile"] + common_args(project_dir))
        assert code == 1, out
        e215_lines = [line for line in out.splitlines() if "E215" in line]
        assert e215_lines, out
        says_ten = False
        for line in e215_lines:
            message = line.split("E215", 1)[1]
            if re.search(r"(?<![0-9.])10(?![0-9])", message):
                says_ten = True
        assert says_ten, out
    finally:
        if adapter == "postgres" and schema is not None:
            try:
                pg_exec(dsn, 'drop schema if exists "' + schema + '" cascade')
            except Exception:
                pass