# hotdocs-criterion: sha256:d535de2394bed0ccde000d2e17d6a250f0b56ac8ed2e01c6dbb9f02d2019cc8b
"""CS-MAC-005: unquoted numeric defaults round-trip on duckdb and postgres,
and a leading-zero number default is refused with E215 at compile time."""

import io
import json
import math
import os
import re
import sys
import uuid
from decimal import Decimal

import pytest

import compile_task  # noqa: F401
import dmt_cli


PROJECT = "mac005"


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def run_dmt(capsys, argv):
    capsys.readouterr()
    old_stdin = sys.stdin
    sys.stdin = io.StringIO("")
    try:
        try:
            code = dmt_cli.main(list(argv))
        except SystemExit as exc:
            code = exc.code
    finally:
        sys.stdin = old_stdin
    captured = capsys.readouterr()
    if code is None:
        code = 0
    return code, captured.out + "\n" + captured.err


def model_text(c_default_text):
    lines = [
        "version: 1",
        "entities:",
        "  - name: num_t",
        "    columns:",
        "      - name: id",
        "        type: bigint",
        "        primary_key: true",
    ]
    cols = [
        ("a", "integer", "0"),
        ("b", "integer", "-3"),
        ("c", "decimal(5,2)", c_default_text),
        ("d", "float64", "1e-7"),
        ("e", "float64", "1E+3"),
        ("f", "decimal(38,0)", "99999999999999999999999999999999999999"),
        ("g", "decimal(38,10)", "-9999999999999999999999999999.0000000001"),
        ("h", "string", "null"),
    ]
    for name, typ, default in cols:
        lines.append("      - name: " + name)
        lines.append("        type: " + typ)
        lines.append("        default: " + default)
    return "\n".join(lines) + "\n"


def write_project(root, output_lines):
    root.mkdir(parents=True, exist_ok=True)
    (root / "dmt_project.yml").write_text(
        "name: " + PROJECT + "\nconfig-version: 1\n", encoding="utf-8"
    )
    profile = [
        PROJECT + ":",
        "  target: dev",
        "  outputs:",
        "    dev:",
    ] + ["      " + line for line in output_lines]
    (root / "profiles.yml").write_text("\n".join(profile) + "\n", encoding="utf-8")
    models = root / "models"
    models.mkdir(exist_ok=True)
    (models / "num_t.yml").write_text(model_text("1.50"), encoding="utf-8")


def pg_connect(dsn):
    psycopg = pytest.importorskip("psycopg")
    conn = psycopg.connect(dsn)
    conn.autocommit = True
    return conn


class Target:
    def __init__(self, kind, root):
        self.kind = kind
        self.root = root
        self.schema = None
        self.dsn = None
        self.db_path = None

    def query_row(self):
        sql_insert = "insert into " + self.qualified() + " (id) values (1)"
        sql_select = (
            "select a, b, c, d, e, f, g, h from " + self.qualified() + " where id = 1"
        )
        if self.kind == "duckdb":
            duckdb = pytest.importorskip("duckdb")
            conn = duckdb.connect(self.db_path)
            try:
                conn.execute(sql_insert)
                return conn.execute(sql_select).fetchone()
            finally:
                conn.close()
        conn = pg_connect(self.dsn)
        try:
            cur = conn.cursor()
            cur.execute(sql_insert)
            cur.execute(sql_select)
            return cur.fetchone()
        finally:
            conn.close()

    def qualified(self):
        return '"' + self.schema + '"."num_t"'


@pytest.fixture(params=["duckdb", "postgres"])
def target(request, tmp_path, monkeypatch):
    monkeypatch.delenv("DMT_TARGET", raising=False)
    monkeypatch.delenv("DMT_PROFILES_DIR", raising=False)
    root = tmp_path / "proj"
    t = Target(request.param, root)
    if request.param == "duckdb":
        pytest.importorskip("duckdb")
        t.schema = "main"
        t.db_path = str(tmp_path / "num.duckdb")
        write_project(
            root,
            [
                "type: duckdb",
                "path: " + json.dumps(t.db_path),
                "schema: main",
            ],
        )
        yield t
        return
    dsn = os.environ.get("DMT_TEST_POSTGRES_DSN")
    if not dsn:
        pytest.skip("DMT_TEST_POSTGRES_DSN is not set")
    pytest.importorskip("psycopg")
    t.dsn = dsn
    t.schema = "dmt_mac005_" + uuid.uuid4().hex[:12]
    write_project(
        root,
        [
            "type: postgres",
            "dsn: " + json.dumps(dsn),
            "schema: " + t.schema,
        ],
    )
    try:
        yield t
    finally:
        try:
            conn = pg_connect(dsn)
            try:
                conn.cursor().execute(
                    'drop schema if exists "' + t.schema + '" cascade'
                )
            finally:
                conn.close()
        except Exception:
            pass


def common(t):
    return ["--project-dir", str(t.root), "--profiles-dir", str(t.root)]


def as_decimal(value):
    return Decimal(str(value))


def test_cs_mac_005_numeric_defaults(target, capsys):
    code, out = run_dmt(capsys, ["apply"] + common(target))
    assert code == 0, out
    assert "Converged: a fresh plan has no changes." in out, out

    code, out = run_dmt(capsys, ["plan"] + common(target) + ["--detailed-exitcode"])
    assert code == 0, out

    row = target.query_row()
    assert row is not None
    a, b, c, d, e, f, g, h = row
    assert int(a) == 0
    assert int(b) == -3
    assert as_decimal(c) == Decimal("1.50")
    assert math.isclose(float(d), 1e-7, rel_tol=1e-9)
    assert math.isclose(float(e), 1000.0, rel_tol=1e-12)
    assert as_decimal(f) == Decimal("99999999999999999999999999999999999999")
    assert as_decimal(g) == Decimal("-9999999999999999999999999999.0000000001")
    assert h is None

    model = target.root / "models" / "num_t.yml"
    model.write_text(model_text("010"), encoding="utf-8")
    code, out = run_dmt(capsys, ["compile"] + common(target))
    assert code == 1, out
    e215_lines = [line for line in out.splitlines() if "E215" in line]
    assert e215_lines, out
    assert any(
        re.search(r"(?<![0-9.])10(?![0-9])", line) for line in e215_lines
    ), out