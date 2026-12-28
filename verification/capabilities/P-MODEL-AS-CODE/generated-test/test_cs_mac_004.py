# hotdocs-criterion: sha256:0945a9416512331831db05baa9d541e6376d341de3e47771196b2bd2df0beab5
"""CS-MAC-004: raw SQL defaults that PostgreSQL prints with more casts.

Given a postgres target and entity cast_t whose d, n and r columns carry
raw SQL defaults, "dmt apply" does not converge and prints a
"write in the model:" hint for n and r (not d); writing those hints into
the model makes the plan converge; a later change of r's default is
planned, applied, and takes effect.
"""

import decimal
import datetime
import json
import os
import re
import uuid

import pytest

import compile_task  # noqa: F401  (component under test, imported plainly)
import dmt_cli


DSN_VAR = "DMT_TEST_POSTGRES_DSN"
PROJECT = "cast_proj"
HINT_MARK = "write in the model:"


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _connect(dsn):
    try:
        import psycopg  # type: ignore

        conn = psycopg.connect(dsn, autocommit=True)
        return conn
    except ImportError:
        pass
    try:
        import psycopg2  # type: ignore
    except ImportError:
        pytest.skip("no PostgreSQL driver (psycopg or psycopg2) installed")
    conn = psycopg2.connect(dsn)
    conn.autocommit = True
    return conn


def _exec(conn, sql, params=None):
    cur = conn.cursor()
    try:
        if params is None:
            cur.execute(sql)
        else:
            cur.execute(sql, params)
        try:
            return cur.fetchall()
        except Exception:
            return None
    finally:
        cur.close()


def _run(capsys, project_dir, verb, *extra):
    capsys.readouterr()
    argv = [
        verb,
        "--project-dir",
        str(project_dir),
        "--profiles-dir",
        str(project_dir),
        "--target",
        "dev",
    ] + list(extra)
    try:
        code = dmt_cli.main(argv)
    except SystemExit as exc:  # pragma: no cover - defensive
        code = exc.code
    captured = capsys.readouterr()
    text = (captured.out or "") + "\n" + (captured.err or "")
    return code, text


_QUALIFIED = re.compile(r'cast_t"?\s*\.\s*"?([A-Za-z_][A-Za-z0-9_]*)"?')
_COLUMN_WORD = re.compile(r'\bcolumns?\s+"?([A-Za-z_][A-Za-z0-9_]*)"?', re.IGNORECASE)


def _columns_named(line):
    names = set(m.group(1).lower() for m in _QUALIFIED.finditer(line))
    if names:
        return names
    names = set(m.group(1).lower() for m in _COLUMN_WORD.finditer(line))
    if names:
        return names
    # last resort: standalone single tokens equal to one of our column names
    tokens = re.findall(r'(?<![A-Za-z0-9_\'.])([A-Za-z_][A-Za-z0-9_]*)(?![A-Za-z0-9_\'(])', line)
    return set(t.lower() for t in tokens if t.lower() in ("d", "n", "r"))


def _hints(text):
    """Map column name -> hint text after 'write in the model: '."""
    lines = text.splitlines()
    hints = {}
    for i, line in enumerate(lines):
        if HINT_MARK not in line:
            continue
        j = i - 1
        while j >= 0 and not lines[j].strip():
            j -= 1
        if j < 0:
            continue
        group = lines[j]
        hint = line.split(HINT_MARK, 1)[1].strip()
        for col in _columns_named(group):
            hints[col] = hint
    return hints


def _default_line_index(lines, column):
    """Index of the `default:` line belonging to column `column`."""
    in_col = False
    for idx, line in enumerate(lines):
        stripped = line.strip()
        if stripped.startswith("- name:"):
            in_col = stripped == "- name: " + column
            continue
        if in_col and stripped.startswith("default:"):
            return idx
    raise AssertionError("no default line for column " + column)


def _replace_default(model_path, column, entry):
    with open(model_path, "r", encoding="utf-8") as fh:
        lines = fh.read().split("\n")
    idx = _default_line_index(lines, column)
    indent = lines[idx][: len(lines[idx]) - len(lines[idx].lstrip())]
    lines[idx] = indent + entry
    with open(model_path, "w", encoding="utf-8") as fh:
        fh.write("\n".join(lines))


MODEL_TEXT = (
    "version: 1\n"
    "entities:\n"
    "  - name: cast_t\n"
    "    columns:\n"
    "      - name: id\n"
    "        type: bigint\n"
    "        primary_key: true\n"
    "      - name: d\n"
    "        type: date\n"
    "        default: {sql: \"'2020-01-01'::date + 1\"}\n"
    "      - name: n\n"
    "        type: integer\n"
    "        default: {sql: \"('1' || '2')::integer\"}\n"
    "      - name: r\n"
    "        type: decimal(10,2)\n"
    "        default: {sql: \"'5'::numeric / 2\"}\n"
)


@pytest.fixture
def pg():
    dsn = os.environ.get(DSN_VAR)
    if not dsn:
        pytest.skip(DSN_VAR + " is not set")
    try:
        conn = _connect(dsn)
    except Exception as exc:  # connection failure
        pytest.skip("cannot connect to PostgreSQL: " + repr(exc))
    schema = "dmt_mac004_" + uuid.uuid4().hex[:12]
    try:
        yield dsn, conn, schema
    finally:
        try:
            _exec(conn, 'DROP SCHEMA IF EXISTS "' + schema + '" CASCADE')
        finally:
            conn.close()


def _write_project(tmp_path, dsn, schema):
    project_dir = tmp_path / "proj"
    (project_dir / "models").mkdir(parents=True)
    (project_dir / "dmt_project.yml").write_text(
        "name: " + PROJECT + "\nconfig-version: 1\n", encoding="utf-8"
    )
    (project_dir / "profiles.yml").write_text(
        PROJECT + ":\n"
        "  target: dev\n"
        "  outputs:\n"
        "    dev:\n"
        "      type: postgres\n"
        "      dsn: " + json.dumps(dsn) + "\n"
        "      schema: " + json.dumps(schema) + "\n",
        encoding="utf-8",
    )
    model_path = project_dir / "models" / "cast_t.yml"
    model_path.write_text(MODEL_TEXT, encoding="utf-8")
    return project_dir, model_path


def _insert_and_read(conn, schema, row_id):
    table = '"' + schema + '".cast_t'
    _exec(conn, "INSERT INTO " + table + " (id) VALUES (" + str(int(row_id)) + ")")
    rows = _exec(conn, "SELECT d, n, r FROM " + table + " WHERE id = " + str(int(row_id)))
    assert rows and len(rows) == 1, rows
    return rows[0]


def test_cs_mac_004_cast_defaults_hints_converge(tmp_path, capsys, pg):
    dsn, conn, schema = pg
    project_dir, model_path = _write_project(tmp_path, dsn, schema)

    # When "dmt apply" runs
    code, out = _run(capsys, project_dir, "apply")
    assert code == 1, out
    assert "Apply did not converge" in out, out
    hints = _hints(out)
    assert "n" in hints, out
    assert "r" in hints, out
    assert "d" not in hints, out
    for col in ("n", "r"):
        assert hints[col].startswith("default:"), hints[col]

    # When n's and r's default entries are replaced by the hints
    _replace_default(model_path, "n", hints["n"])
    _replace_default(model_path, "r", hints["r"])

    code, out = _run(capsys, project_dir, "plan", "--detailed-exitcode")
    assert code == 0, out

    d, n, r = _insert_and_read(conn, schema, 1)
    assert d == datetime.date(2020, 1, 2)
    assert n == 12
    assert decimal.Decimal(str(r)) == decimal.Decimal("2.50")

    # When r's default is changed
    _replace_default(model_path, "r", "default: {sql: \"'5'::integer / 2\"}")

    code, out = _run(capsys, project_dir, "plan", "--detailed-exitcode")
    assert code == 2, out
    change_lines = [
        line
        for line in out.splitlines()
        if "default" in line.lower() and "r" in _columns_named(line)
    ]
    assert change_lines, out

    code, out = _run(capsys, project_dir, "apply")
    assert code == 1, out
    hints = _hints(out)
    assert "r" in hints, out

    _d, _n, r2 = _insert_and_read(conn, schema, 2)
    assert decimal.Decimal(str(r2)) == decimal.Decimal("2.00")