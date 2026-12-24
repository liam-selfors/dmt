# hotdocs-criterion: sha256:d5059e66cf91fdf0751f550c5e000c3308321609312cf822ea0d7bc912bf4734
"""CS-MAC-005: unquoted numeric defaults (and default: null) converge on
duckdb and postgres, insert the declared values, and a leading-zero
default is refused at compile time with an E215 that says to write 10."""

import os
import re
import uuid
from decimal import Decimal
from pathlib import Path

import pytest

import compile_task  # noqa: F401  (component under test is importable)
import dmt_cli


CONVERGED = "Converged: a fresh plan has no changes."


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def column_lines(c_default):
    return [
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
    ]


def write_model(project_dir, c_default):
    models = project_dir / "models"
    models.mkdir(parents=True, exist_ok=True)
    (models / "num.yml").write_text("\n".join(column_lines(c_default)) + "\n")


def write_project(project_dir, output_lines):
    project_dir.mkdir(parents=True, exist_ok=True)
    (project_dir / "dmt_project.yml").write_text(
        "name: numproj\nconfig-version: 1\n"
    )
    profile = [
        "numproj:",
        "  target: dev",
        "  outputs:",
        "    dev:",
    ] + ["      " + line for line in output_lines]
    (project_dir / "profiles.yml").write_text("\n".join(profile) + "\n")
    write_model(project_dir, "1.50")


def run(capsys, argv):
    capsys.readouterr()
    try:
        code = dmt_cli.main(argv)
    except SystemExit as exc:
        if exc.code is None:
            code = 0
        elif isinstance(exc.code, int):
            code = exc.code
        else:
            code = 1
    captured = capsys.readouterr()
    return code, captured.out + captured.err


def common(project_dir):
    return [
        "--project-dir", str(project_dir),
        "--profiles-dir", str(project_dir),
        "--target", "dev",
    ]


def pg_module():
    try:
        import psycopg  # type: ignore
        return psycopg
    except ImportError:
        pass
    try:
        import psycopg2  # type: ignore
        return psycopg2
    except ImportError:
        return None


EXPECTED = {
    "a": 0,
    "b": -3,
    "c": Decimal("1.50"),
    "d": 1e-7,
    "e": 1000.0,
    "f": Decimal("99999999999999999999999999999999999999"),
    "g": Decimal("-9999999999999999999999999999.0000000001"),
}


def check_row(row):
    a, b, c, d, e, f, g, h = row
    got = {"a": a, "b": b, "c": c, "d": d, "e": e, "f": f, "g": g}
    assert int(got["a"]) == 0 and Decimal(str(got["a"])) == Decimal(0)
    assert int(got["b"]) == -3 and Decimal(str(got["b"])) == Decimal(-3)
    assert Decimal(str(got["c"])) == EXPECTED["c"]
    assert float(got["d"]) == EXPECTED["d"]
    assert float(got["e"]) == EXPECTED["e"]
    assert Decimal(str(got["f"])) == EXPECTED["f"]
    assert Decimal(str(got["g"])) == EXPECTED["g"]
    assert h is None


SELECT_COLS = "a, b, c, d, e, f, g, h"


@pytest.mark.parametrize("adapter", ["duckdb", "postgres"])
def test_cs_mac_005_numeric_defaults(adapter, tmp_path, capsys, monkeypatch):
    monkeypatch.delenv("DMT_PROFILES_DIR", raising=False)
    monkeypatch.delenv("DMT_TARGET", raising=False)

    project_dir = tmp_path / "numproj"
    cleanup = None

    if adapter == "duckdb":
        duckdb = pytest.importorskip("duckdb")
        db_path = str(tmp_path / "numproj.duckdb")
        write_project(
            project_dir,
            ["type: duckdb", "path: " + repr(db_path), "schema: main"],
        )
        schema = "main"
    else:
        dsn = os.environ.get("DMT_TEST_POSTGRES_DSN")
        if not dsn:
            pytest.skip("DMT_TEST_POSTGRES_DSN is not set")
        pg = pg_module()
        if pg is None:
            pytest.skip("no PostgreSQL client library installed")
        schema = "dmt_cs_mac_005_" + uuid.uuid4().hex[:12]
        write_project(
            project_dir,
            ["type: postgres", "dsn: " + repr(dsn), "schema: " + repr(schema)],
        )

        def cleanup():
            conn = pg.connect(dsn)
            try:
                conn.autocommit = True
                cur = conn.cursor()
                cur.execute('DROP SCHEMA IF EXISTS "' + schema + '" CASCADE')
            finally:
                conn.close()

    try:
        code, out = run(capsys, ["apply"] + common(project_dir))
        assert code == 0, out
        assert CONVERGED in out, out

        code, out = run(capsys, ["plan", "--detailed-exitcode"] + common(project_dir))
        assert code == 0, out

        if adapter == "duckdb":
            conn = duckdb.connect(db_path)
            try:
                conn.execute("INSERT INTO main.num_t (id) VALUES (1)")
                row = conn.execute(
                    "SELECT " + SELECT_COLS + " FROM main.num_t WHERE id = 1"
                ).fetchone()
            finally:
                conn.close()
        else:
            conn = pg.connect(dsn)
            try:
                cur = conn.cursor()
                cur.execute('INSERT INTO "' + schema + '".num_t (id) VALUES (1)')
                conn.commit()
                cur.execute(
                    "SELECT " + SELECT_COLS + ' FROM "' + schema
                    + '".num_t WHERE id = 1'
                )
                row = cur.fetchone()
            finally:
                conn.close()
        assert row is not None
        check_row(tuple(row))

        # c's default written with a leading zero is refused at compile.
        write_model(project_dir, "010")
        code, out = run(capsys, ["compile"] + common(project_dir))
        assert code == 1, out
        e215_lines = [line for line in out.splitlines() if "E215" in line]
        assert e215_lines, out
        assert any(
            re.search(r"(?<![0-9.])10(?![0-9])", line) for line in e215_lines
        ), out
    finally:
        if cleanup is not None:
            cleanup()