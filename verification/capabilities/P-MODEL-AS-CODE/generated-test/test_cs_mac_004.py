# hotdocs-criterion: sha256:d7a078e8897b7798912accfaba7e2979c0ff00ffc2e0420d2711511a958516df
"""CS-MAC-004: raw SQL defaults that PostgreSQL prints with more casts.

The first apply cannot converge for n and r, because PostgreSQL prints
their defaults with extra casts; it prints a "write in the model:" hint
for each. Writing the hint into the model makes the plan converge.
Changing r's default to a different expression is a real change.
"""

import datetime
import decimal
import os
import re
import uuid

import pytest

import compile_task  # noqa: F401  (component under test)
import dmt_cli


HINT_MARK = "write in the model:"
HINT_PREFIX = "write in the model: "

D_LINE = "        default: {sql: \"'2020-01-01'::date + 1\"}\n"
N_LINE = "        default: {sql: \"('1' || '2')::integer\"}\n"
R_LINE = "        default: {sql: \"'5'::numeric / 2\"}\n"
R_CHANGED_LINE = "        default: {sql: \"'5'::integer / 2\"}\n"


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
        pytest.skip("no PostgreSQL driver (psycopg or psycopg2) is installed")
    conn = psycopg2.connect(dsn)
    conn.autocommit = True
    return conn


def _execute(conn, sql, params=None, fetch=False):
    cur = conn.cursor()
    try:
        cur.execute(sql, params)
        if fetch:
            return cur.fetchall()
        return None
    finally:
        cur.close()


def _model_text():
    return (
        "version: 1\n"
        "entities:\n"
        "  - name: cast_t\n"
        "    columns:\n"
        "      - name: id\n"
        "        type: bigint\n"
        "        primary_key: true\n"
        "      - name: d\n"
        "        type: date\n"
        + D_LINE
        + "      - name: n\n"
        "        type: integer\n"
        + N_LINE
        + "      - name: r\n"
        "        type: decimal(10,2)\n"
        + R_LINE
    )


def _run(capsys, argv):
    capsys.readouterr()
    try:
        code = dmt_cli.main(argv)
    except SystemExit as exc:  # pragma: no cover - defensive
        code = exc.code
    captured = capsys.readouterr()
    if code is None:
        code = 0
    return int(code), captured.out + "\n" + captured.err


_QUALIFIED = re.compile(r"cast_t\.([A-Za-z_][A-Za-z0-9_]*)")
_BARE = re.compile(r"(?<![A-Za-z0-9_'.:])([dnr])(?![A-Za-z0-9_'(])")


def _columns_named(line):
    names = set(_QUALIFIED.findall(line))
    if names:
        return names & {"d", "n", "r"} or names
    return set(_BARE.findall(line))


def _hints(output):
    """Map column name -> list of hint texts (text after the prefix)."""
    lines = output.splitlines()
    hints = {}
    for i, line in enumerate(lines):
        if HINT_MARK not in line:
            continue
        j = i - 1
        while j >= 0 and (not lines[j].strip() or HINT_MARK in lines[j]):
            j -= 1
        group = lines[j] if j >= 0 else ""
        idx = line.find(HINT_PREFIX)
        if idx >= 0:
            text = line[idx + len(HINT_PREFIX):].rstrip()
        else:
            text = line[line.find(HINT_MARK) + len(HINT_MARK):].strip()
        for col in _columns_named(group):
            hints.setdefault(col, []).append(text)
    return hints


@pytest.fixture
def pg_project(tmp_path, monkeypatch):
    dsn = os.environ.get("DMT_TEST_POSTGRES_DSN")
    if not dsn:
        pytest.skip("DMT_TEST_POSTGRES_DSN is not set")
    conn = _connect(dsn)
    schema = "dmt_cs_mac_004_" + uuid.uuid4().hex[:12]
    _execute(conn, 'drop schema if exists "' + schema + '" cascade')

    project = tmp_path / "proj"
    (project / "models").mkdir(parents=True)
    (project / "dmt_project.yml").write_text(
        "name: cast_proj\n" "config-version: 1\n"
    )
    (project / "profiles.yml").write_text(
        "cast_proj:\n"
        "  target: pg\n"
        "  outputs:\n"
        "    pg:\n"
        "      type: postgres\n"
        "      dsn: \"{{ env_var('DMT_TEST_POSTGRES_DSN') }}\"\n"
        "      schema: " + schema + "\n"
    )
    model = project / "models" / "cast_t.yml"
    model.write_text(_model_text())

    monkeypatch.delenv("DMT_TARGET", raising=False)
    monkeypatch.delenv("DMT_PROFILES_DIR", raising=False)
    monkeypatch.chdir(project)
    try:
        yield {
            "conn": conn,
            "schema": schema,
            "project": project,
            "model": model,
        }
    finally:
        try:
            _execute(conn, 'drop schema if exists "' + schema + '" cascade')
        finally:
            conn.close()


def _common(project):
    return ["--project-dir", str(project), "--profiles-dir", str(project)]


def _replace_line(model, old_line, new_line):
    text = model.read_text()
    assert old_line in text, "expected line not found in model: " + repr(old_line)
    model.write_text(text.replace(old_line, new_line, 1))


def test_cs_mac_004_printed_cast_defaults(pg_project, capsys):
    conn = pg_project["conn"]
    schema = pg_project["schema"]
    project = pg_project["project"]
    model = pg_project["model"]
    common = _common(project)

    # When "dmt apply" runs
    code, out = _run(capsys, ["apply"] + common)
    assert code == 1, out
    assert "Apply did not converge" in out, out
    hints = _hints(out)
    assert hints.get("n"), "no hint for n in:\n" + out
    assert hints.get("r"), "no hint for r in:\n" + out
    assert not hints.get("d"), "unexpected hint for d in:\n" + out

    n_hint = hints["n"][0]
    r_hint = hints["r"][0]
    assert n_hint.startswith("default:"), n_hint
    assert r_hint.startswith("default:"), r_hint

    # When the whole default entry of n and r is replaced by the hint text
    _replace_line(model, N_LINE, "        " + n_hint + "\n")
    _replace_line(model, R_LINE, "        " + r_hint + "\n")

    code, out = _run(capsys, ["plan", "--detailed-exitcode"] + common)
    assert code == 0, out

    _execute(conn, 'insert into "' + schema + '".cast_t (id) values (1)')
    rows = _execute(
        conn,
        'select d, n, r from "' + schema + '".cast_t where id = 1',
        fetch=True,
    )
    assert len(rows) == 1
    d_val, n_val, r_val = rows[0]
    assert d_val == datetime.date(2020, 1, 2)
    assert n_val == 12
    assert decimal.Decimal(r_val) == decimal.Decimal("2.50")
    assert str(r_val) == "2.50"

    # When r's default is changed to {sql: "'5'::integer / 2"}
    _replace_line(model, "        " + r_hint + "\n", R_CHANGED_LINE)

    code, out = _run(capsys, ["plan", "--detailed-exitcode"] + common)
    assert code == 2, out
    default_lines = [
        ln for ln in out.splitlines() if "default" in ln.lower()
    ]
    assert any("r" in _columns_named(ln) for ln in default_lines), (
        "no change of r's default in plan output:\n" + out
    )
    assert not any(
        ("n" in _columns_named(ln) or "d" in _columns_named(ln))
        and "r" not in _columns_named(ln)
        for ln in default_lines
        if HINT_MARK not in ln
    ), "plan changes a default other than r's:\n" + out

    code, out = _run(capsys, ["apply"] + common)
    assert code == 1, out
    hints = _hints(out)
    assert hints.get("r"), "no hint for r in:\n" + out

    _execute(conn, 'insert into "' + schema + '".cast_t (id) values (2)')
    rows = _execute(
        conn,
        'select r from "' + schema + '".cast_t where id = 2',
        fetch=True,
    )
    assert len(rows) == 1
    assert decimal.Decimal(rows[0][0]) == decimal.Decimal("2.00")
    assert str(rows[0][0]) == "2.00"