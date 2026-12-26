# hotdocs-criterion: sha256:a921c6a58034caf265cbdacaea7cc45f9d4e18e94ed3eb3d31b2ed31beae1dea
"""CS-MAC-004: PostgreSQL defaults that it prints with more casts get a
"write in the model:" hint; writing the hint makes the plan converge."""

import datetime
import decimal
import json
import os
import re
import subprocess
import sys
import uuid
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


HINT = "write in the model:"
HINT_PREFIX = "write in the model: "
COLUMNS = ("d", "n", "r")


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


# ---------------------------------------------------------------- database

def _connect(dsn):
    try:
        import psycopg  # noqa: F401
        conn = psycopg.connect(dsn)
        conn.autocommit = True
        return conn
    except ImportError:
        pass
    try:
        import psycopg2
    except ImportError:
        pytest.skip("neither psycopg nor psycopg2 is installed")
    conn = psycopg2.connect(dsn)
    conn.autocommit = True
    return conn


def _execute(dsn, sql, fetch=False):
    conn = _connect(dsn)
    try:
        cur = conn.cursor()
        cur.execute(sql)
        rows = cur.fetchall() if fetch else None
        cur.close()
        return rows
    finally:
        conn.close()


def _qi(name):
    return '"' + name.replace('"', '""') + '"'


# ---------------------------------------------------------------- dmt runs

def _python_path():
    entries = [p for p in sys.path if isinstance(p, str) and p]
    mod_file = Path(dmt_cli.__file__).resolve()
    mod_dir = mod_file.parent.parent if mod_file.name == "__init__.py" else mod_file.parent
    entries.insert(0, str(mod_dir))
    existing = os.environ.get("PYTHONPATH")
    if existing:
        entries.append(existing)
    return os.pathsep.join(entries)


def run_dmt(project_dir, *args):
    argv = list(args) + ["--project-dir", str(project_dir), "--profiles-dir", str(project_dir)]
    code = "import sys\nimport dmt_cli\nsys.exit(dmt_cli.main(sys.argv[1:]))\n"
    env = dict(os.environ)
    env["PYTHONPATH"] = _python_path()
    env.pop("DMT_TARGET", None)
    env.pop("DMT_PROFILES_DIR", None)
    proc = subprocess.run(
        [sys.executable, "-c", code] + argv,
        cwd=str(project_dir),
        env=env,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        timeout=600,
    )
    return proc.returncode, proc.stdout + "\n" + proc.stderr


# ---------------------------------------------------------------- output parsing

_QUALIFIED = re.compile(r'cast_t"?\s*\.\s*"?([A-Za-z_][A-Za-z0-9_]*)')
_SINGLE = re.compile(r'(?<![A-Za-z0-9_])([dnr])(?![A-Za-z0-9_])')


def column_named(line):
    """The column of cast_t that a plan/apply group line names, or None."""
    found = [c for c in _QUALIFIED.findall(line) if c in COLUMNS]
    if found:
        return found[0]
    singles = sorted(set(_SINGLE.findall(line)))
    if len(singles) == 1:
        return singles[0]
    return None


def hints(output):
    """Map column -> hint text (after 'write in the model: ')."""
    result = {}
    lines = output.splitlines()
    for i, line in enumerate(lines):
        if HINT not in line:
            continue
        j = i - 1
        while j >= 0 and (not lines[j].strip() or HINT in lines[j]):
            j -= 1
        if j < 0:
            continue
        col = column_named(lines[j])
        if col is None:
            continue
        idx = line.index(HINT)
        text = line[idx + len(HINT):].strip()
        result[col] = text
    return result


# ---------------------------------------------------------------- project

def default_line(sql_text):
    return "default: {sql: " + json.dumps(sql_text) + "}"


def write_model(project_dir, defaults):
    ind = "        "
    text = (
        "version: 1\n"
        "entities:\n"
        "  - name: cast_t\n"
        "    columns:\n"
        "      - name: id\n"
        + ind + "type: bigint\n"
        + ind + "primary_key: true\n"
        "      - name: d\n"
        + ind + "type: date\n"
        + ind + defaults["d"] + "\n"
        "      - name: n\n"
        + ind + "type: integer\n"
        + ind + defaults["n"] + "\n"
        "      - name: r\n"
        + ind + "type: decimal(10,2)\n"
        + ind + defaults["r"] + "\n"
    )
    models = Path(project_dir) / "models"
    models.mkdir(parents=True, exist_ok=True)
    (models / "cast_t.yml").write_text(text, encoding="utf-8")


def write_project(project_dir, dsn, schema):
    project_dir = Path(project_dir)
    (project_dir / "dmt_project.yml").write_text(
        "name: mac4\nconfig-version: 1\n", encoding="utf-8"
    )
    profiles = (
        "mac4:\n"
        "  target: dev\n"
        "  outputs:\n"
        "    dev:\n"
        "      type: postgres\n"
        "      dsn: " + json.dumps(dsn) + "\n"
        "      schema: " + json.dumps(schema) + "\n"
    )
    (project_dir / "profiles.yml").write_text(profiles, encoding="utf-8")


def insert_and_read(dsn, schema, row_id):
    rows = _execute(
        dsn,
        "insert into " + _qi(schema) + ".cast_t (id) values (" + repr(int(row_id))
        + ") returning d, n, r",
        fetch=True,
    )
    assert rows and len(rows) == 1
    return rows[0]


# ---------------------------------------------------------------- the test

def test_cs_mac_004_postgres_cast_defaults_hint(tmp_path):
    dsn = os.environ.get("DMT_TEST_POSTGRES_DSN")
    if not dsn:
        pytest.skip("DMT_TEST_POSTGRES_DSN is not set")
    _connect(dsn).close()

    schema = "dmt_mac4_" + uuid.uuid4().hex[:10]
    project_dir = tmp_path / "proj"
    project_dir.mkdir()
    write_project(project_dir, dsn, schema)

    defaults = {
        "d": default_line("'2020-01-01'::date + 1"),
        "n": default_line("('1' || '2')::integer"),
        "r": default_line("'5'::numeric / 2"),
    }
    write_model(project_dir, defaults)

    try:
        # First apply: does not converge, hints for n and r, none for d.
        code, out = run_dmt(project_dir, "apply")
        assert code == 1, out
        assert "Apply did not converge" in out, out
        found = hints(out)
        assert "n" in found, out
        assert "r" in found, out
        assert "d" not in found, out
        for col in ("n", "r"):
            assert found[col].startswith("default:"), (col, found[col], out)

        # Write each hint as the column's whole default entry.
        defaults["n"] = found["n"]
        defaults["r"] = found["r"]
        write_model(project_dir, defaults)

        code, out = run_dmt(project_dir, "plan", "--detailed-exitcode")
        assert code == 0, out

        d, n, r = insert_and_read(dsn, schema, 1)
        assert d == datetime.date(2020, 1, 2)
        assert n == 12
        assert decimal.Decimal(str(r)) == decimal.Decimal("2.50")

        # Change r's default to integer division.
        defaults["r"] = default_line("'5'::integer / 2")
        write_model(project_dir, defaults)

        code, out = run_dmt(project_dir, "plan", "--detailed-exitcode")
        assert code == 2, out
        assert any(
            "default" in line.lower() and column_named(line) == "r"
            for line in out.splitlines()
        ), out

        code, out = run_dmt(project_dir, "apply")
        assert code == 1, out
        assert "r" in hints(out), out

        _, _, r2 = insert_and_read(dsn, schema, 2)
        assert decimal.Decimal(str(r2)) == decimal.Decimal("2.00")
    finally:
        try:
            _execute(dsn, "drop schema if exists " + _qi(schema) + " cascade")
        except Exception:
            pass