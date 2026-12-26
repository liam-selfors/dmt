# hotdocs-criterion: sha256:9d6deca0ce82976e62898e92ee9f1824475d4ec70bcd0f49e5d85008537134b9
"""CS-MAC-004: raw SQL defaults that PostgreSQL prints with more casts.

On a postgres target, "dmt apply" of entity cast_t does not converge and
prints a "write in the model:" hint for n and r (never for d); writing those
hints into the model makes the plan converge; changing r's default again is
planned as a change, applied without converging, and takes effect.
"""

import datetime
import json
import os
import re
import uuid
from decimal import Decimal

import pytest

import dmt_cli


HINT_MARK = "write in the model:"
COLUMNS = ("d", "n", "r")


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _psycopg():
    return pytest.importorskip("psycopg")


def _connect(dsn):
    psycopg = _psycopg()
    return psycopg.connect(dsn, autocommit=True)


def _exec(dsn, sql, params=None, fetch=False):
    conn = _connect(dsn)
    try:
        cur = conn.cursor()
        try:
            cur.execute(sql, params)
            if fetch:
                return cur.fetchall()
            return None
        finally:
            cur.close()
    finally:
        conn.close()


def _run(capsys, args):
    capsys.readouterr()
    try:
        rc = dmt_cli.main(list(args))
    except SystemExit as exc:
        code = exc.code
        rc = code if isinstance(code, int) else (0 if code is None else 1)
    captured = capsys.readouterr()
    return rc, captured.out, captured.err


def _col_tokens(line):
    """The cast_t columns (d, n, r) a line names."""
    qualified = set()
    for col in COLUMNS:
        if re.search(r"cast_t\.\"?" + col + r"(?![A-Za-z0-9_$])", line):
            qualified.add(col)
    if qualified:
        return qualified
    found = set()
    for col in COLUMNS:
        if re.search(r"(?<![A-Za-z0-9_$'])" + col + r"(?![A-Za-z0-9_$'])", line):
            found.add(col)
    return found


def _hints(*streams):
    """Map column -> list of hint texts (text after 'write in the model: ')."""
    hints = {}
    for text in streams:
        lines = text.splitlines()
        for i, line in enumerate(lines):
            pos = line.find(HINT_MARK)
            if pos < 0:
                continue
            hint = line[pos + len(HINT_MARK):].strip()
            j = i - 1
            while j >= 0 and not lines[j].strip():
                j -= 1
            if j < 0:
                continue
            group = lines[j]
            for col in _col_tokens(group):
                hints.setdefault(col, []).append(hint)
    return hints


def _model_text(defaults):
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
        "        " + defaults["d"],
        "      - name: n",
        "        type: integer",
        "        " + defaults["n"],
        "      - name: r",
        "        type: decimal(10,2)",
        "        " + defaults["r"],
    ]
    return "\n".join(lines) + "\n"


@pytest.fixture
def pg_dsn():
    dsn = os.environ.get("DMT_TEST_POSTGRES_DSN")
    if not dsn:
        pytest.skip("DMT_TEST_POSTGRES_DSN is not set")
    _psycopg()
    return dsn


def test_cs_mac_004_postgres_cast_defaults(tmp_path, capsys, monkeypatch, pg_dsn):
    schema = "dmt_cs_mac_004_" + uuid.uuid4().hex[:10]
    project = tmp_path / "proj"
    (project / "models").mkdir(parents=True)

    (project / "dmt_project.yml").write_text(
        "name: cast_proj\n"
        "config-version: 1\n"
        "profile: cast_proj\n"
    )
    (project / "profiles.yml").write_text(
        "cast_proj:\n"
        "  target: dev\n"
        "  outputs:\n"
        "    dev:\n"
        "      type: postgres\n"
        "      dsn: " + json.dumps(pg_dsn) + "\n"
        "      schema: " + schema + "\n"
    )

    defaults = {
        "d": 'default: {sql: "\'2020-01-01\'::date + 1"}',
        "n": 'default: {sql: "(\'1\' || \'2\')::integer"}',
        "r": 'default: {sql: "\'5\'::numeric / 2"}',
    }
    model_path = project / "models" / "cast_t.yml"
    model_path.write_text(_model_text(defaults))

    monkeypatch.delenv("DMT_PROFILES_DIR", raising=False)
    monkeypatch.delenv("DMT_TARGET", raising=False)
    monkeypatch.chdir(project)

    common = ["--project-dir", str(project), "--profiles-dir", str(project),
              "--target", "dev"]

    try:
        # Step 1: apply does not converge; hints for n and r, none for d.
        rc, out, err = _run(capsys, ["apply"] + common)
        both = out + "\n" + err
        assert rc == 1, both
        assert "Apply did not converge" in both, both
        hints = _hints(out, err)
        assert hints.get("n"), "no hint for n:\n" + both
        assert hints.get("r"), "no hint for r:\n" + both
        assert not hints.get("d"), "unexpected hint for d:\n" + both

        # Step 2: write the hints into the model; the plan converges.
        defaults["n"] = hints["n"][0]
        defaults["r"] = hints["r"][0]
        for col in ("n", "r"):
            assert defaults[col].startswith("default:"), defaults[col]
        model_path.write_text(_model_text(defaults))

        rc, out, err = _run(capsys, ["plan", "--detailed-exitcode"] + common)
        assert rc == 0, out + "\n" + err

        table = '"' + schema + '".cast_t'
        _exec(pg_dsn, "insert into " + table + " (id) values (1)")
        rows = _exec(pg_dsn, "select d, n, r from " + table + " where id = 1",
                     fetch=True)
        assert len(rows) == 1
        d_val, n_val, r_val = rows[0]
        assert d_val == datetime.date(2020, 1, 2)
        assert n_val == 12
        assert Decimal(str(r_val)) == Decimal("2.50")
        assert str(r_val) == "2.50"

        # Step 3: change r's default.
        defaults["r"] = 'default: {sql: "\'5\'::integer / 2"}'
        model_path.write_text(_model_text(defaults))

        rc, out, err = _run(capsys, ["plan", "--detailed-exitcode"] + common)
        both = out + "\n" + err
        assert rc == 2, both
        assert any(
            "default" in line.lower() and "r" in _col_tokens(line)
            for line in both.splitlines()
        ), "no change of r's default in plan:\n" + both

        rc, out, err = _run(capsys, ["apply"] + common)
        both = out + "\n" + err
        assert rc == 1, both
        hints = _hints(out, err)
        assert hints.get("r"), "no hint for r after change:\n" + both

        _exec(pg_dsn, "insert into " + table + " (id) values (2)")
        rows = _exec(pg_dsn, "select r from " + table + " where id = 2",
                     fetch=True)
        assert len(rows) == 1
        assert Decimal(str(rows[0][0])) == Decimal("2.00")
    finally:
        try:
            _exec(pg_dsn, 'drop schema if exists "' + schema + '" cascade')
        except Exception:
            pass