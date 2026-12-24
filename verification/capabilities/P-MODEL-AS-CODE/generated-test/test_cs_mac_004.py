# hotdocs-criterion: sha256:229f631995e7198b1418fc67d40f48b94681a4f38bcde0a4892a1171188eb4cd
"""CS-MAC-004: raw SQL defaults with casts converge on postgres, and a
changed raw default is planned as a change and applied."""

import datetime
import decimal
import io
import json
import os
import re
import sys
import uuid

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


MARKER = "write in the model:"
COLUMNS = ("d", "n", "r")


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _connect(dsn):
    try:
        import psycopg  # noqa: F401
    except ImportError:
        psycopg = None
    if psycopg is not None:
        return psycopg.connect(dsn, autocommit=True)
    try:
        import psycopg2
    except ImportError:
        pytest.skip("no postgres driver (psycopg or psycopg2) is installed")
    conn = psycopg2.connect(dsn)
    conn.autocommit = True
    return conn


def _exec(dsn, sql, fetch=False):
    conn = _connect(dsn)
    try:
        cur = conn.cursor()
        cur.execute(sql)
        rows = cur.fetchall() if fetch else None
        cur.close()
        return rows
    finally:
        conn.close()


def _sql_default(sql_text):
    return "{sql: " + json.dumps(sql_text) + "}"


def _write_project(project_dir, schema, dsn, defaults):
    with open(os.path.join(project_dir, "dmt_project.yml"), "w") as f:
        f.write("name: cs_mac_004\nconfig-version: 1\n")
    with open(os.path.join(project_dir, "profiles.yml"), "w") as f:
        f.write(
            "cs_mac_004:\n"
            "  target: dev\n"
            "  outputs:\n"
            "    dev:\n"
            "      type: postgres\n"
            "      dsn: " + json.dumps(dsn) + "\n"
            "      schema: " + json.dumps(schema) + "\n"
        )
    models = os.path.join(project_dir, "models")
    os.makedirs(models, exist_ok=True)
    text = (
        "version: 1\n"
        "entities:\n"
        "  - name: cast_t\n"
        "    columns:\n"
        "      - name: id\n"
        "        type: bigint\n"
        "        primary_key: true\n"
        "      - name: d\n"
        "        type: date\n"
        "        default: " + defaults["d"] + "\n"
        "      - name: n\n"
        "        type: integer\n"
        "        default: " + defaults["n"] + "\n"
        "      - name: r\n"
        "        type: decimal(10,2)\n"
        "        default: " + defaults["r"] + "\n"
    )
    with open(os.path.join(models, "cast_t.yml"), "w") as f:
        f.write(text)


def _run(capfd, monkeypatch, argv):
    monkeypatch.setattr(sys, "stdin", io.StringIO("yes\n" * 10))
    capfd.readouterr()
    try:
        code = dmt_cli.main(list(argv))
    except SystemExit as exc:
        code = exc.code if isinstance(exc.code, int) else (0 if exc.code is None else 1)
    out, err = capfd.readouterr()
    return code, out + "\n" + err


def _column_of(line, value_text):
    idx = line.find(MARKER)
    prefix = line[:idx]
    m = re.search(r"cast_t\.\"?([A-Za-z_][A-Za-z0-9_]*)", line)
    if m and m.group(1).lower() in COLUMNS:
        return m.group(1).lower()
    m = re.search(r"column\s+\"?([A-Za-z_][A-Za-z0-9_]*)", prefix, re.IGNORECASE)
    if m and m.group(1).lower() in COLUMNS:
        return m.group(1).lower()
    words = [w.lower() for w in re.findall(r"[A-Za-z_][A-Za-z0-9_]*", prefix)]
    hits = [w for w in words if w in COLUMNS]
    if len(hits) == 1:
        return hits[0]
    low = value_text.lower()
    if "date" in low:
        return "d"
    if "||" in low:
        return "n"
    if "numeric" in low or "/" in low:
        return "r"
    return None


def _value_of(line):
    rest = line[line.find(MARKER) + len(MARKER):].strip().strip("`").strip()
    if rest.startswith("default:"):
        rest = rest[len("default:"):].strip()
    if rest.startswith("{"):
        return rest
    if rest.startswith("sql:"):
        return "{" + rest + "}"
    return _sql_default(rest)


def _put_lines_in_model(output, defaults):
    applied = []
    for line in output.splitlines():
        if MARKER not in line:
            continue
        value = _value_of(line)
        col = _column_of(line, value)
        assert col is not None, "cannot tell which column this line is for: " + repr(line)
        defaults[col] = value
        applied.append(col)
    return applied


def _row(dsn, schema, row_id):
    table = '"' + schema + '"."cast_t"'
    _exec(dsn, "INSERT INTO " + table + " (id) VALUES (" + str(int(row_id)) + ")")
    rows = _exec(
        dsn,
        "SELECT d, n, r FROM " + table + " WHERE id = " + str(int(row_id)),
        fetch=True,
    )
    assert len(rows) == 1
    return rows[0]


def test_cs_mac_004_raw_defaults_with_casts_converge(tmp_path, capfd, monkeypatch):
    dsn = os.environ.get("DMT_TEST_POSTGRES_DSN")
    if not dsn:
        pytest.skip("DMT_TEST_POSTGRES_DSN is not set")
    _connect(dsn).close()

    schema = "dmt_cs_mac_004_" + uuid.uuid4().hex[:12]
    project_dir = str(tmp_path / "proj")
    os.makedirs(project_dir)
    common = ["--project-dir", project_dir, "--profiles-dir", project_dir]

    defaults = {
        "d": _sql_default("'2020-01-01'::date + 1"),
        "n": _sql_default("('1' || '2')::integer"),
        "r": _sql_default("'5'::numeric / 2"),
    }
    _write_project(project_dir, schema, dsn, defaults)

    try:
        code, out = _run(capfd, monkeypatch, ["apply"] + common)
        assert code == 0, out
        _put_lines_in_model(out, defaults)
        _write_project(project_dir, schema, dsn, defaults)

        code, out = _run(capfd, monkeypatch, ["plan"] + common + ["--detailed-exitcode"])
        assert code == 0, out

        d, n, r = _row(dsn, schema, 1)
        assert d == datetime.date(2020, 1, 2)
        assert n == 12
        assert decimal.Decimal(str(r)) == decimal.Decimal("2.50")

        defaults["r"] = _sql_default("'5'::integer / 2")
        _write_project(project_dir, schema, dsn, defaults)

        code, out = _run(capfd, monkeypatch, ["plan"] + common + ["--detailed-exitcode"])
        assert code == 2, out
        default_lines = [l for l in out.splitlines() if "default" in l.lower()]
        assert default_lines, out
        assert any(
            re.search(r"(cast_t\.\"?r\b)|(\br\b)", l) for l in default_lines
        ), out

        code, out = _run(capfd, monkeypatch, ["apply"] + common)
        assert code == 0, out
        _put_lines_in_model(out, defaults)
        _write_project(project_dir, schema, dsn, defaults)

        _d2, _n2, r2 = _row(dsn, schema, 2)
        assert decimal.Decimal(str(r2)) == decimal.Decimal("2.00")
    finally:
        try:
            _exec(dsn, 'DROP SCHEMA IF EXISTS "' + schema + '" CASCADE')
        except Exception:
            pass