# hotdocs-criterion: sha256:4b06272cf6a0cbe367f6faa00f0fe4bb9b998fb448fc2b450ae5480a8a515fab
"""CS-MAC-005: unquoted numeric defaults converge on duckdb and postgres,
and a leading-zero numeric default is rejected at compile with E215."""

import json
import os
import re
import uuid
from decimal import Decimal

import pytest

import compile_task  # noqa: F401  (component under test is importable)
import dmt_cli


PROJECT_NAME = "num_proj"

EXPECTED_C = Decimal("1.50")
EXPECTED_F = Decimal("99999999999999999999999999999999999999")
EXPECTED_G = Decimal("-9999999999999999999999999999.0000000001")


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def model_text(c_default_text):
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
        "        default: " + c_default_text,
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
    ]
    return "\n".join(lines) + "\n"


def write_project(project_dir, output_lines, c_default_text="1.50"):
    project_dir.mkdir(parents=True, exist_ok=True)
    (project_dir / "dmt_project.yml").write_text(
        "name: " + PROJECT_NAME + "\nconfig-version: 1\n", encoding="utf-8"
    )
    profiles = [
        PROJECT_NAME + ":",
        "  target: dev",
        "  outputs:",
        "    dev:",
    ] + ["      " + line for line in output_lines]
    (project_dir / "profiles.yml").write_text("\n".join(profiles) + "\n", encoding="utf-8")
    models = project_dir / "models"
    models.mkdir(exist_ok=True)
    (models / "num_t.yml").write_text(model_text(c_default_text), encoding="utf-8")


def run_dmt(capfd, project_dir, verb, *extra):
    argv = [verb, "--project-dir", str(project_dir), "--profiles-dir", str(project_dir)] + list(extra)
    capfd.readouterr()
    try:
        code = dmt_cli.main(argv)
    except SystemExit as exc:  # argparse or explicit exits
        code = exc.code if isinstance(exc.code, int) else (0 if exc.code is None else 1)
    captured = capfd.readouterr()
    return code, captured.out + captured.err


def check_row(row):
    a, b, c, d, e, f, g, h = row
    assert int(a) == 0
    assert int(b) == -3
    assert Decimal(str(c)) == EXPECTED_C
    assert float(d) == 1e-7
    assert float(e) == 1000.0
    assert Decimal(str(f)) == EXPECTED_F
    assert Decimal(str(g)) == EXPECTED_G
    assert h is None


def check_compile_rejects_leading_zero(capfd, project_dir):
    (project_dir / "models" / "num_t.yml").write_text(model_text("010"), encoding="utf-8")
    code, out = run_dmt(capfd, project_dir, "compile")
    assert code == 1, out
    e215_lines = [line for line in out.splitlines() if "E215" in line]
    assert e215_lines, out
    assert any(re.search(r"(?<![0-9.])10(?![0-9])", line) for line in e215_lines), out


def apply_and_plan(capfd, project_dir):
    code, out = run_dmt(capfd, project_dir, "apply")
    assert code == 0, out
    assert "Converged: a fresh plan has no changes." in out, out
    code, out = run_dmt(capfd, project_dir, "plan", "--detailed-exitcode")
    assert code == 0, out


def test_cs_mac_005_duckdb(tmp_path, capfd, monkeypatch):
    duckdb = pytest.importorskip("duckdb")
    monkeypatch.delenv("DMT_TARGET", raising=False)
    monkeypatch.delenv("DMT_PROFILES_DIR", raising=False)
    project_dir = tmp_path / "proj"
    db_path = tmp_path / "num.duckdb"
    write_project(
        project_dir,
        ["type: duckdb", "path: " + json.dumps(str(db_path)), "schema: main"],
    )
    monkeypatch.chdir(project_dir)

    apply_and_plan(capfd, project_dir)

    con = duckdb.connect(str(db_path))
    try:
        con.execute("insert into main.num_t (id) values (1)")
        row = con.execute(
            "select a, b, c, d, e, f, g, h from main.num_t where id = 1"
        ).fetchone()
    finally:
        con.close()
    check_row(row)

    check_compile_rejects_leading_zero(capfd, project_dir)


def _pg_connect(dsn):
    try:
        import psycopg  # type: ignore

        return psycopg.connect(dsn, autocommit=True)
    except ImportError:
        pass
    try:
        import psycopg2  # type: ignore
    except ImportError:
        pytest.skip("no PostgreSQL driver (psycopg or psycopg2) installed")
    conn = psycopg2.connect(dsn)
    conn.autocommit = True
    return conn


def test_cs_mac_005_postgres(tmp_path, capfd, monkeypatch):
    dsn = os.environ.get("DMT_TEST_POSTGRES_DSN")
    if not dsn:
        pytest.skip("DMT_TEST_POSTGRES_DSN is not set")
    monkeypatch.delenv("DMT_TARGET", raising=False)
    monkeypatch.delenv("DMT_PROFILES_DIR", raising=False)
    schema = "dmt_cs_mac_005_" + uuid.uuid4().hex[:12]
    project_dir = tmp_path / "proj"
    write_project(
        project_dir,
        ["type: postgres", "dsn: " + json.dumps(dsn), "schema: " + schema],
    )
    monkeypatch.chdir(project_dir)

    conn = _pg_connect(dsn)
    try:
        apply_and_plan(capfd, project_dir)

        cur = conn.cursor()
        cur.execute("insert into " + schema + ".num_t (id) values (1)")
        cur.execute(
            "select a, b, c, d, e, f, g, h from " + schema + ".num_t where id = 1"
        )
        row = cur.fetchone()
        cur.close()
        check_row(row)

        check_compile_rejects_leading_zero(capfd, project_dir)
    finally:
        try:
            cur = conn.cursor()
            cur.execute("drop schema if exists " + schema + " cascade")
            cur.close()
        finally:
            conn.close()