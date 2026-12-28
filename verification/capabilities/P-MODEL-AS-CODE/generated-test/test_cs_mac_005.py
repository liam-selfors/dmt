# hotdocs-criterion: sha256:c4f38bc33a1feb5cd9df795e36ab7ab6f4704efab383a476de6e06fd5572f8e3
"""CS-MAC-005: unquoted numeric defaults round-trip on duckdb and postgres,
and a leading-zero default (010) is refused by compile with E215."""

import io
import json
import math
import os
import re
import uuid
from decimal import Decimal

import pytest

import compile_task  # noqa: F401  (component under test is importable)
import dmt_cli


PROJECT_NAME = "num_proj"

F_VALUE = Decimal("99999999999999999999999999999999999999")
G_VALUE = Decimal("-9999999999999999999999999999.0000000001")


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def model_text(c_default):
    lines = [
        "version: 1",
        "entities:",
        "  - name: num_t",
        "    columns:",
        "      - name: id",
        "        type: bigint",
        "        primary_key: true",
        "      - name: a",
        "        type: integer",
        "        default: 0",
        "      - name: b",
        "        type: integer",
        "        default: -3",
        "      - name: c",
        "        type: decimal(5,2)",
        "        default: " + c_default,
        "      - name: d",
        "        type: float64",
        "        default: 1e-7",
        "      - name: e",
        "        type: float64",
        "        default: 1E+3",
        "      - name: f",
        "        type: decimal(38,0)",
        "        default: 99999999999999999999999999999999999999",
        "      - name: g",
        "        type: decimal(38,10)",
        "        default: -9999999999999999999999999999.0000000001",
        "      - name: h",
        "        type: string",
        "        default: null",
        "",
    ]
    return "\n".join(lines)


def write_project(project_dir, output_lines, c_default="1.50"):
    os.makedirs(os.path.join(project_dir, "models"), exist_ok=True)
    with open(os.path.join(project_dir, "dmt_project.yml"), "w") as fh:
        fh.write("name: " + PROJECT_NAME + "\n" + "config-version: 1\n")
    profile = [
        PROJECT_NAME + ":",
        "  target: dev",
        "  outputs:",
        "    dev:",
    ] + ["      " + line for line in output_lines]
    with open(os.path.join(project_dir, "profiles.yml"), "w") as fh:
        fh.write("\n".join(profile) + "\n")
    write_model(project_dir, c_default)


def write_model(project_dir, c_default):
    with open(os.path.join(project_dir, "models", "num_t.yml"), "w") as fh:
        fh.write(model_text(c_default))


def run_dmt(capfd, monkeypatch, project_dir, argv):
    monkeypatch.setattr("sys.stdin", io.StringIO(""))
    capfd.readouterr()
    full = list(argv) + ["--project-dir", project_dir, "--profiles-dir", project_dir]
    try:
        code = dmt_cli.main(full)
    except SystemExit as exc:  # pragma: no cover - defensive
        code = exc.code if isinstance(exc.code, int) else 1
    captured = capfd.readouterr()
    return code, captured.out + captured.err


def check_row(row):
    a, b, c, d, e, f, g, h = row
    assert a == 0
    assert b == -3
    assert Decimal(str(c)) == Decimal("1.50")
    assert math.isclose(float(d), 1e-7, rel_tol=1e-12)
    assert math.isclose(float(e), 1000.0, rel_tol=1e-12)
    assert Decimal(str(f)) == F_VALUE
    assert Decimal(str(g)) == G_VALUE
    assert h is None


SELECT_COLS = "a, b, c, d, e, f, g, h"


def check_e215(capfd, monkeypatch, project_dir):
    write_model(project_dir, "010")
    code, out = run_dmt(capfd, monkeypatch, project_dir, ["compile"])
    assert code == 1, out
    e215_lines = [line for line in out.splitlines() if "E215" in line]
    assert e215_lines, out
    assert any(
        re.search(r"(?<![0-9.])10(?![0-9])", line) for line in e215_lines
    ), out


def apply_and_plan(capfd, monkeypatch, project_dir):
    code, out = run_dmt(capfd, monkeypatch, project_dir, ["apply"])
    assert code == 0, out
    assert "Converged: a fresh plan has no changes." in out, out
    code, out = run_dmt(
        capfd, monkeypatch, project_dir, ["plan", "--detailed-exitcode"]
    )
    assert code == 0, out


@pytest.fixture(autouse=True)
def _clean_env(monkeypatch):
    monkeypatch.delenv("DMT_TARGET", raising=False)
    monkeypatch.delenv("DMT_PROFILES_DIR", raising=False)


def test_cs_mac_005_duckdb(tmp_path, capfd, monkeypatch):
    duckdb = pytest.importorskip("duckdb")
    project_dir = str(tmp_path / "proj")
    os.makedirs(project_dir)
    db_path = str(tmp_path / "num.duckdb")
    write_project(
        project_dir,
        [
            "type: duckdb",
            "path: " + json.dumps(db_path),
            "schema: main",
        ],
    )
    monkeypatch.chdir(project_dir)

    apply_and_plan(capfd, monkeypatch, project_dir)

    con = duckdb.connect(db_path)
    try:
        con.execute("insert into main.num_t (id) values (1)")
        row = con.execute(
            "select " + SELECT_COLS + " from main.num_t where id = 1"
        ).fetchone()
    finally:
        con.close()
    check_row(row)

    check_e215(capfd, monkeypatch, project_dir)


def _pg_connect(dsn):
    try:
        import psycopg  # type: ignore

        conn = psycopg.connect(dsn)
        conn.autocommit = True
        return conn
    except ImportError:
        pass
    try:
        import psycopg2  # type: ignore
    except ImportError:
        pytest.skip("no PostgreSQL driver installed")
    conn = psycopg2.connect(dsn)
    conn.autocommit = True
    return conn


def test_cs_mac_005_postgres(tmp_path, capfd, monkeypatch):
    dsn = os.environ.get("DMT_TEST_POSTGRES_DSN")
    if not dsn:
        pytest.skip("DMT_TEST_POSTGRES_DSN is not set")
    conn = _pg_connect(dsn)
    schema = "dmt_mac005_" + uuid.uuid4().hex[:12]
    project_dir = str(tmp_path / "proj")
    os.makedirs(project_dir)
    write_project(
        project_dir,
        [
            "type: postgres",
            "dsn: " + json.dumps(dsn),
            "schema: " + schema,
        ],
    )
    monkeypatch.chdir(project_dir)
    try:
        apply_and_plan(capfd, monkeypatch, project_dir)

        cur = conn.cursor()
        cur.execute("insert into " + schema + ".num_t (id) values (1)")
        cur.execute(
            "select " + SELECT_COLS + " from " + schema + ".num_t where id = 1"
        )
        row = cur.fetchone()
        cur.close()
        check_row(row)

        check_e215(capfd, monkeypatch, project_dir)
    finally:
        try:
            cur = conn.cursor()
            cur.execute("drop schema if exists " + schema + " cascade")
            cur.close()
        finally:
            conn.close()