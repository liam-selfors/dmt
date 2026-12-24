# hotdocs-criterion: sha256:f1f705c61a371296c5849bacb17dbb5b3f56d6bc02dbc297e918903a0d4a2e90
"""CS-MAC-004: raw SQL defaults that PostgreSQL prints differently get a
"write in the model:" hint, and writing the hint converges the plan."""

import datetime
import decimal
import os
import re
import subprocess
import sys
import uuid
from pathlib import Path

import pytest

import compile_task  # noqa: F401  (component under test)
import dmt_cli


HINT_MARK = "write in the model:"
HINT_PREFIX = "write in the model: "

N_DEFAULT_LINE = "        default: {sql: \"('1' || '2')::integer\"}"
R_DEFAULT_LINE = "        default: {sql: \"'5'::numeric / 2\"}"
R_INTEGER_DEFAULT_LINE = "        default: {sql: \"'5'::integer / 2\"}"


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _driver():
    try:
        import psycopg  # type: ignore

        return psycopg
    except Exception:
        return None


def _connect(dsn):
    mod = _driver()
    return mod.connect(dsn, autocommit=True)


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


def _cli_path_entry():
    f = Path(dmt_cli.__file__).resolve()
    if f.name == "__init__.py":
        return str(f.parent.parent)
    return str(f.parent)


def run_dmt(project_dir, *args):
    env = dict(os.environ)
    env.pop("DMT_TARGET", None)
    env.pop("DMT_PROFILES_DIR", None)
    entries = [_cli_path_entry()] + [p for p in sys.path if p]
    if env.get("PYTHONPATH"):
        entries.append(env["PYTHONPATH"])
    env["PYTHONPATH"] = os.pathsep.join(entries)
    argv = list(args) + [
        "--project-dir",
        str(project_dir),
        "--profiles-dir",
        str(project_dir),
        "--target",
        "dev",
    ]
    code = (
        "import sys, dmt_cli\n"
        "sys.exit(dmt_cli.main(sys.argv[1:]))\n"
    )
    proc = subprocess.run(
        [sys.executable, "-c", code] + argv,
        cwd=str(project_dir),
        env=env,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        timeout=600,
    )
    return proc.returncode, proc.stdout


def names_column(line, column):
    pattern = r"(?<![A-Za-z0-9_$])" + re.escape(column) + r"(?![A-Za-z0-9_$])"
    return re.search(pattern, line) is not None


def hints_by_column(output, columns):
    lines = output.splitlines()
    result = {c: [] for c in columns}
    for i, line in enumerate(lines):
        pos = line.find(HINT_PREFIX)
        if pos < 0:
            if HINT_MARK in line:
                pos = line.find(HINT_MARK)
                text = line[pos + len(HINT_MARK):].strip()
            else:
                continue
        else:
            text = line[pos + len(HINT_PREFIX):].strip()
        j = i - 1
        while j >= 0 and not lines[j].strip():
            j -= 1
        if j < 0 or HINT_MARK in lines[j]:
            continue
        group = lines[j]
        for c in columns:
            if names_column(group, c):
                result[c].append(text)
    return result


def model_text(n_line, r_line):
    lines = [
        "version: 1",
        "entities:",
        "  - name: cast_t",
        "    columns:",
        "      - name: id",
        "        type: bigint",
        "        primary_key: true",
        "      - name: d",
        "        type: date",
        "        default: {sql: \"'2020-01-01'::date + 1\"}",
        "      - name: n",
        "        type: integer",
        n_line,
        "      - name: r",
        "        type: decimal(10,2)",
        r_line,
    ]
    return "\n".join(lines) + "\n"


def write_project(project_dir, schema):
    (project_dir / "models").mkdir(parents=True)
    (project_dir / "dmt_project.yml").write_text(
        "name: castproj\n" + "config-version: 1\n"
    )
    profiles = (
        "castproj:\n"
        + "  target: dev\n"
        + "  outputs:\n"
        + "    dev:\n"
        + "      type: postgres\n"
        + "      dsn: \"{{ env_var('DMT_TEST_POSTGRES_DSN') }}\"\n"
        + "      schema: "
        + schema
        + "\n"
    )
    (project_dir / "profiles.yml").write_text(profiles)
    (project_dir / "models" / "cast.yml").write_text(
        model_text(N_DEFAULT_LINE, R_DEFAULT_LINE)
    )


def test_cs_mac_004_raw_sql_default_hints(tmp_path):
    dsn = os.environ.get("DMT_TEST_POSTGRES_DSN")
    if not dsn:
        pytest.skip("DMT_TEST_POSTGRES_DSN is not set")
    if _driver() is None:
        pytest.skip("no PostgreSQL driver (psycopg) installed")

    schema = "dmt_cs_mac_004_" + uuid.uuid4().hex[:12]
    project_dir = tmp_path / "castproj"
    write_project(project_dir, schema)
    model_path = project_dir / "models" / "cast.yml"

    _execute(dsn, "CREATE SCHEMA " + schema)
    try:
        # When "dmt apply" runs
        code, out = run_dmt(project_dir, "apply")
        assert code == 1, out
        assert "Apply did not converge" in out, out
        hints = hints_by_column(out, ["d", "n", "r"])
        assert len(hints["n"]) >= 1, out
        assert len(hints["r"]) >= 1, out
        assert hints["d"] == [], out

        hint_n = hints["n"][0]
        hint_r = hints["r"][0]
        assert hint_n.startswith("default:"), hint_n
        assert hint_r.startswith("default:"), hint_r

        # Replace the whole default entries of n and r with the hints
        text = model_path.read_text()
        assert N_DEFAULT_LINE in text and R_DEFAULT_LINE in text
        model_path.write_text(model_text("        " + hint_n, "        " + hint_r))

        code, out = run_dmt(project_dir, "plan", "--detailed-exitcode")
        assert code == 0, out

        _execute(dsn, "INSERT INTO " + schema + ".cast_t (id) VALUES (1)")
        rows = _execute(
            dsn,
            "SELECT d, n, r FROM " + schema + ".cast_t WHERE id = 1",
            fetch=True,
        )
        assert len(rows) == 1
        d_val, n_val, r_val = rows[0]
        assert d_val == datetime.date(2020, 1, 2)
        assert n_val == 12
        assert decimal.Decimal(str(r_val)) == decimal.Decimal("2.50")
        assert str(r_val) == "2.50"

        # When r's default is changed to {sql: "'5'::integer / 2"}
        model_path.write_text(
            model_text("        " + hint_n, R_INTEGER_DEFAULT_LINE)
        )

        code, out = run_dmt(project_dir, "plan", "--detailed-exitcode")
        assert code == 2, out
        assert any(
            names_column(line, "r") and "default" in line.lower()
            for line in out.splitlines()
        ), out

        code, out = run_dmt(project_dir, "apply")
        assert code == 1, out
        hints = hints_by_column(out, ["d", "n", "r"])
        assert len(hints["r"]) >= 1, out

        _execute(dsn, "INSERT INTO " + schema + ".cast_t (id) VALUES (2)")
        rows = _execute(
            dsn,
            "SELECT r FROM " + schema + ".cast_t WHERE id = 2",
            fetch=True,
        )
        assert len(rows) == 1
        assert decimal.Decimal(str(rows[0][0])) == decimal.Decimal("2.00")
        assert str(rows[0][0]) == "2.00"
    finally:
        try:
            _execute(dsn, "DROP SCHEMA IF EXISTS " + schema + " CASCADE")
        except Exception:
            pass