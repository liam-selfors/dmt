# hotdocs-criterion: sha256:1dd5e89b4b50a1c3fe578b2be9efffe9d9c147ce71020839674ff6653de90f52
"""CS-MAC-004: raw-SQL defaults that PostgreSQL prints with more casts.

On a postgres target, `dmt apply` reports non-convergence with a
"write in the model:" hint for each default PostgreSQL prints differently.
Writing that hint into the model makes the plan converge. A later edit to the
default is planned as a change and applied.
"""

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


HINT_MARK = "write in the model:"

D_LINE = "        default: {sql: \"'2020-01-01'::date + 1\"}"
N_LINE = "        default: {sql: \"('1' || '2')::integer\"}"
R_LINE = "        default: {sql: \"'5'::numeric / 2\"}"
R_NEW_LINE = "        default: {sql: \"'5'::integer / 2\"}"
INDENT = "        "


def _connect(dsn):
    try:
        import psycopg  # type: ignore

        conn = psycopg.connect(dsn)
        conn.autocommit = True
        return conn
    except ImportError:
        pass
    try:
        import psycopg2  # type: ignore

        conn = psycopg2.connect(dsn)
        conn.autocommit = True
        return conn
    except ImportError:
        pytest.skip("no PostgreSQL driver (psycopg or psycopg2) installed")


def _dmt_import_dir():
    path = Path(dmt_cli.__file__).resolve()
    if path.name == "__init__.py":
        return str(path.parent.parent)
    return str(path.parent)


def run_dmt(project_dir, *args):
    script = (
        "import sys\n"
        "sys.path.insert(0, " + repr(_dmt_import_dir()) + ")\n"
        "import dmt_cli\n"
        "sys.exit(dmt_cli.main(sys.argv[1:]))\n"
    )
    env = dict(os.environ)
    env.pop("DMT_TARGET", None)
    env["DMT_PROFILES_DIR"] = str(project_dir)
    argv = [sys.executable, "-c", script] + list(args) + [
        "--project-dir",
        str(project_dir),
        "--profiles-dir",
        str(project_dir),
    ]
    proc = subprocess.run(
        argv,
        cwd=str(project_dir),
        env=env,
        capture_output=True,
        text=True,
        timeout=600,
    )
    return proc.returncode, (proc.stdout or "") + "\n" + (proc.stderr or "")


def names_column(line, column):
    pattern = r"(?<![A-Za-z0-9_$])" + re.escape(column) + r"(?![A-Za-z0-9_$])"
    return re.search(pattern, line) is not None


def hints_by_column(output, columns=("d", "n", "r")):
    """Map each column to the list of hint texts (text after the mark)."""
    lines = output.splitlines()
    result = {c: [] for c in columns}
    for i, line in enumerate(lines):
        if HINT_MARK not in line:
            continue
        j = i - 1
        while j >= 0 and not lines[j].strip():
            j -= 1
        if j < 0:
            continue
        group = lines[j]
        if HINT_MARK in group:
            continue
        text = line.split(HINT_MARK + " ", 1)[1] if (HINT_MARK + " ") in line else line.split(HINT_MARK, 1)[1]
        text = text.strip()
        for c in columns:
            if names_column(group, c):
                result[c].append(text)
    return result


def write_project(project_dir, dsn, schema):
    (project_dir / "models").mkdir(parents=True)
    (project_dir / "dmt_project.yml").write_text(
        "name: proj\nconfig-version: 1\n", encoding="utf-8"
    )
    (project_dir / "profiles.yml").write_text(
        "proj:\n"
        "  target: dev\n"
        "  outputs:\n"
        "    dev:\n"
        "      type: postgres\n"
        "      dsn: " + json.dumps(dsn) + "\n"
        "      schema: " + schema + "\n",
        encoding="utf-8",
    )
    model = "\n".join(
        [
            "version: 1",
            "entities:",
            "  - name: cast_t",
            "    columns:",
            "      - name: id",
            "        type: bigint",
            "        primary_key: true",
            "      - name: d",
            "        type: date",
            D_LINE,
            "      - name: n",
            "        type: integer",
            N_LINE,
            "      - name: r",
            "        type: decimal(10,2)",
            R_LINE,
            "",
        ]
    )
    model_path = project_dir / "models" / "cast.yml"
    model_path.write_text(model, encoding="utf-8")
    return model_path


def replace_line(path, old_line, new_line):
    text = path.read_text(encoding="utf-8")
    lines = text.split("\n")
    count = lines.count(old_line)
    assert count == 1, "expected exactly one line " + repr(old_line) + " in model file"
    lines[lines.index(old_line)] = new_line
    path.write_text("\n".join(lines), encoding="utf-8")


def insert_and_read(conn, schema, row_id):
    cur = conn.cursor()
    qualified = '"' + schema + '".cast_t'
    cur.execute("INSERT INTO " + qualified + " (id) VALUES (" + str(int(row_id)) + ")")
    cur.execute("SELECT d, n, r FROM " + qualified + " WHERE id = " + str(int(row_id)))
    row = cur.fetchone()
    cur.close()
    return row


@pytest.fixture
def pg():
    dsn = os.environ.get("DMT_TEST_POSTGRES_DSN")
    if not dsn:
        pytest.skip("DMT_TEST_POSTGRES_DSN is not set")
    schema = "dmt_cs_mac_004_" + uuid.uuid4().hex[:12]
    conn = _connect(dsn)
    try:
        yield dsn, schema, conn
    finally:
        try:
            cur = conn.cursor()
            cur.execute('DROP SCHEMA IF EXISTS "' + schema + '" CASCADE')
            cur.close()
        finally:
            conn.close()


def test_cs_mac_004_postgres_printed_defaults(tmp_path, pg):
    dsn, schema, conn = pg
    project_dir = tmp_path / "proj"
    model_path = write_project(project_dir, dsn, schema)

    # First apply: does not converge; hints for n and r, none for d.
    code, out = run_dmt(project_dir, "apply")
    assert code == 1, "apply exit " + str(code) + ":\n" + out
    assert "Apply did not converge" in out, out
    hints = hints_by_column(out)
    assert len(hints["n"]) >= 1, "no hint for n:\n" + out
    assert len(hints["r"]) >= 1, "no hint for r:\n" + out
    assert hints["d"] == [], "unexpected hint for d:\n" + out

    n_hint = hints["n"][0]
    r_hint = hints["r"][0]
    assert n_hint.startswith("default:"), n_hint
    assert r_hint.startswith("default:"), r_hint

    # Write the hints into the model, replacing the whole default entries.
    replace_line(model_path, N_LINE, INDENT + n_hint)
    replace_line(model_path, R_LINE, INDENT + r_hint)

    code, out = run_dmt(project_dir, "plan", "--detailed-exitcode")
    assert code == 0, "plan exit " + str(code) + ":\n" + out

    d, n, r = insert_and_read(conn, schema, 1)
    assert d == datetime.date(2020, 1, 2)
    assert n == 12
    assert decimal.Decimal(str(r)) == decimal.Decimal("2.50")

    # Change r's default.
    replace_line(model_path, INDENT + r_hint, R_NEW_LINE)

    code, out = run_dmt(project_dir, "plan", "--detailed-exitcode")
    assert code == 2, "plan exit " + str(code) + ":\n" + out
    assert any(
        names_column(line, "r") and "default" in line.lower()
        for line in out.splitlines()
    ), "no change of r's default in plan output:\n" + out

    code, out = run_dmt(project_dir, "apply")
    assert code == 1, "apply exit " + str(code) + ":\n" + out
    hints = hints_by_column(out)
    assert len(hints["r"]) >= 1, "no hint for r:\n" + out

    _, _, r2 = insert_and_read(conn, schema, 2)
    assert decimal.Decimal(str(r2)) == decimal.Decimal("2.00")