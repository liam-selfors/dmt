# hotdocs-criterion: sha256:1bbddbee84d92768f8285d1986a48e5eb944c52c8b8d10c2c2aa22fe0d442f30
import json
import os
import uuid
from pathlib import Path

import pytest

import interop_task


DSN_VAR = "DMT_TEST_POSTGRES_DSN"


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


# ---------------------------------------------------------------------------
# A small YAML reader (no third-party packages): block mappings and
# sequences, flow sequences and mappings, quoted and plain scalars,
# and block scalars.
# ---------------------------------------------------------------------------

def _plain_scalar(text):
    t = text.strip()
    if t in ("", "~", "null", "Null", "NULL"):
        return None
    if t in ("true", "True", "TRUE"):
        return True
    if t in ("false", "False", "FALSE"):
        return False
    try:
        if t.lstrip("+-").isdigit():
            return int(t)
    except ValueError:
        pass
    try:
        if any(c.isdigit() for c in t) and all(c in "0123456789+-.eE" for c in t):
            return float(t)
    except ValueError:
        pass
    return t


def _read_double(s, i):
    # s[i] == '"'
    i += 1
    out = []
    escapes = {"n": "\n", "t": "\t", '"': '"', "\\": "\\", "/": "/", "r": "\r", "0": "\0"}
    while i < len(s):
        c = s[i]
        if c == "\\" and i + 1 < len(s):
            nxt = s[i + 1]
            if nxt == "u" and i + 5 < len(s):
                out.append(chr(int(s[i + 2:i + 6], 16)))
                i += 6
                continue
            out.append(escapes.get(nxt, nxt))
            i += 2
            continue
        if c == '"':
            return "".join(out), i + 1
        out.append(c)
        i += 1
    raise ValueError("unterminated double-quoted string: " + s)


def _read_single(s, i):
    # s[i] == "'"
    i += 1
    out = []
    while i < len(s):
        c = s[i]
        if c == "'":
            if i + 1 < len(s) and s[i + 1] == "'":
                out.append("'")
                i += 2
                continue
            return "".join(out), i + 1
        out.append(c)
        i += 1
    raise ValueError("unterminated single-quoted string: " + s)


def _skip_ws(s, i):
    while i < len(s) and s[i] in " \t":
        i += 1
    return i


def _flow_value(s, i, stops):
    i = _skip_ws(s, i)
    if i >= len(s):
        return None, i
    c = s[i]
    if c == "[":
        return _flow_seq(s, i)
    if c == "{":
        return _flow_map(s, i)
    if c == '"':
        return _read_double(s, i)
    if c == "'":
        return _read_single(s, i)
    j = i
    while j < len(s) and s[j] not in stops:
        if s[j] == ":" and ":" in stops and (j + 1 >= len(s) or s[j + 1] in " ,}]"):
            break
        j += 1
    return _plain_scalar(s[i:j]), j


def _flow_seq(s, i):
    i += 1
    items = []
    while True:
        i = _skip_ws(s, i)
        if i < len(s) and s[i] == "]":
            return items, i + 1
        value, i = _flow_value(s, i, ",]")
        items.append(value)
        i = _skip_ws(s, i)
        if i < len(s) and s[i] == ",":
            i += 1
            continue
        if i < len(s) and s[i] == "]":
            return items, i + 1
        raise ValueError("bad flow sequence: " + s)


def _flow_map(s, i):
    i += 1
    result = {}
    while True:
        i = _skip_ws(s, i)
        if i < len(s) and s[i] == "}":
            return result, i + 1
        key, i = _flow_value(s, i, ":,}")
        i = _skip_ws(s, i)
        value = None
        if i < len(s) and s[i] == ":":
            value, i = _flow_value(s, i + 1, ",}")
        result[key] = value
        i = _skip_ws(s, i)
        if i < len(s) and s[i] == ",":
            i += 1
            continue
        if i < len(s) and s[i] == "}":
            return result, i + 1
        raise ValueError("bad flow mapping: " + s)


def _scalar(text):
    t = text.strip()
    if not t:
        return None
    if t[0] in "[{\"'":
        value, _ = _flow_value(t, 0, "")
        return value
    return _plain_scalar(t)


def _split_key(text):
    """Return (key, rest) when text is 'key: rest' / 'key:', else None."""
    i = 0
    if text and text[0] in "\"'":
        try:
            if text[0] == '"':
                key, i = _read_double(text, 0)
            else:
                key, i = _read_single(text, 0)
        except ValueError:
            return None
        if i < len(text) and text[i] == ":" and (i + 1 == len(text) or text[i + 1] == " "):
            return key, text[i + 1:].strip()
        return None
    if text and text[0] in "[{":
        return None
    while i < len(text):
        if text[i] == ":" and (i + 1 == len(text) or text[i + 1] == " "):
            return text[:i].strip(), text[i + 1:].strip()
        if text[i] == " " and i + 1 < len(text) and text[i + 1] == "#":
            return None
        i += 1
    return None


def _strip_comment(text):
    in_s = in_d = False
    for idx, c in enumerate(text):
        if c == "'" and not in_d:
            in_s = not in_s
        elif c == '"' and not in_s:
            in_d = not in_d
        elif c == "#" and not in_s and not in_d and (idx == 0 or text[idx - 1] == " "):
            return text[:idx].rstrip()
    return text


def _parse_block(lines, i, indent):
    if i >= len(lines):
        return None, i
    text = lines[i][1]
    if text == "-" or text.startswith("- "):
        return _parse_seq(lines, i, indent)
    return _parse_map(lines, i, indent)


def _block_scalar(lines, i, indent, style):
    raw = []
    while i < len(lines) and lines[i][0] > indent:
        raw.append(lines[i])
        i += 1
    if not raw:
        return "", i
    base = min(r[0] for r in raw)
    parts = [" " * (r[0] - base) + r[1] for r in raw]
    if style.startswith(">"):
        value = " ".join(parts)
    else:
        value = "\n".join(parts)
    if not style.endswith("-"):
        value += "\n"
    return value, i


def _value_after_key(lines, i, indent, rest):
    if rest == "":
        if i + 1 < len(lines):
            nind, ntext = lines[i + 1]
            if nind > indent or (nind == indent and (ntext == "-" or ntext.startswith("- "))):
                return _parse_block(lines, i + 1, nind)
        return None, i + 1
    if rest[0] in "|>":
        return _block_scalar(lines, i + 1, indent, rest)
    return _scalar(rest), i + 1


def _parse_map(lines, i, indent):
    result = {}
    while i < len(lines) and lines[i][0] == indent:
        text = lines[i][1]
        if text == "-" or text.startswith("- "):
            break
        kv = _split_key(text)
        if kv is None:
            raise ValueError("expected a mapping key: " + text)
        key, rest = kv
        value, i = _value_after_key(lines, i, indent, rest)
        result[key] = value
    return result, i


def _parse_seq(lines, i, indent):
    items = []
    while i < len(lines) and lines[i][0] == indent:
        text = lines[i][1]
        if not (text == "-" or text.startswith("- ")):
            break
        rest = text[1:].lstrip()
        if rest == "":
            if i + 1 < len(lines) and lines[i + 1][0] > indent:
                value, i = _parse_block(lines, i + 1, lines[i + 1][0])
            else:
                value, i = None, i + 1
            items.append(value)
            continue
        new_indent = indent + (len(text) - len(rest))
        if rest.startswith("- ") or rest == "-" or _split_key(rest) is not None:
            lines = lines  # same list; rewrite the current line in place
            lines[i] = (new_indent, rest)
            value, i = _parse_block(lines, i, new_indent)
        else:
            value, i = _scalar(rest), i + 1
        items.append(value)
    return items, i


def parse_yaml(text):
    lines = []
    for raw in text.splitlines():
        if not raw.strip():
            continue
        stripped = raw.lstrip(" ")
        if stripped.startswith("#") or stripped.strip() in ("---", "..."):
            continue
        body = _strip_comment(stripped).rstrip()
        if not body:
            continue
        lines.append((len(raw) - len(stripped), body))
    if not lines:
        return None
    value, _ = _parse_block(lines, 0, lines[0][0])
    return value


# ---------------------------------------------------------------------------
# Fixture: a fresh PostgreSQL schema
# ---------------------------------------------------------------------------

@pytest.fixture
def pg_schema():
    dsn = os.environ.get(DSN_VAR)
    if not dsn:
        pytest.skip(DSN_VAR + " is not set")
    psycopg = pytest.importorskip("psycopg")
    schema = "dmt_itask015_" + uuid.uuid4().hex[:10]
    conn = psycopg.connect(dsn, autocommit=True)
    try:
        conn.execute("CREATE SCHEMA " + schema)
        conn.execute("CREATE TYPE " + schema + ".order_status AS ENUM ('new', 'paid')")
        conn.execute(
            "CREATE TABLE " + schema + ".orders ("
            "id bigint PRIMARY KEY, "
            "status " + schema + ".order_status NOT NULL DEFAULT 'new', "
            "note text, "
            "twice bigint GENERATED ALWAYS AS (id * 2) STORED, "
            "token uuid DEFAULT gen_random_uuid())"
        )
        conn.execute(
            "CREATE UNIQUE INDEX ux_orders_note ON " + schema
            + ".orders (lower(note)) WHERE note IS NOT NULL"
        )
        conn.execute(
            "CREATE VIEW " + schema + ".open_orders AS SELECT id, status, note FROM "
            + schema + ".orders WHERE status = 'new'"
        )
        yield dsn, schema
    finally:
        try:
            conn.execute("DROP SCHEMA IF EXISTS " + schema + " CASCADE")
        finally:
            conn.close()


def _warning_lines(stderr):
    return [line for line in stderr.splitlines() if line.startswith("warning: ")]


def _is_in_order(expected, actual):
    pos = 0
    for line in actual:
        if pos < len(expected) and line == expected[pos]:
            pos += 1
    return pos == len(expected)


def test_ac_itask_015_import_warehouse_warns_skipped_objects(pg_schema, tmp_path, monkeypatch, capsys):
    dsn, schema = pg_schema

    monkeypatch.delenv("DMT_PROFILES_DIR", raising=False)
    monkeypatch.delenv("DMT_TARGET", raising=False)

    project = tmp_path / "shop"
    project.mkdir()
    (project / "dmt_project.yml").write_text(
        "name: shop\nconfig-version: 1\nprofile: shop\n", encoding="utf-8"
    )
    (project / "profiles.yml").write_text(
        "shop:\n"
        "  target: dev\n"
        "  outputs:\n"
        "    dev:\n"
        "      type: postgres\n"
        "      dsn: " + json.dumps(dsn) + "\n"
        "      schema: " + json.dumps(schema) + "\n",
        encoding="utf-8",
    )
    monkeypatch.chdir(tmp_path)

    argv = ["import", "warehouse", "--project-dir", str(project),
            "--schema", schema, "--out", "models"]

    expected_warnings = [
        "warning: skipped column twice on " + schema
        + ".orders: a generated column can't be modelled yet",
        "warning: skipped index ux_orders_note on " + schema
        + ".orders: an expression or partial index can't be modelled yet",
        "warning: skipped view " + schema + ".open_orders: dmt doesn't model views",
    ]

    capsys.readouterr()
    rc = interop_task.main(list(argv))
    out, err = capsys.readouterr()

    assert rc == 0, "stdout:\n" + out + "\nstderr:\n" + err
    assert "Imported 1 table(s)" in out
    assert _warning_lines(err) == expected_warnings

    models_dir = project / "models"
    candidates = sorted(p for p in models_dir.rglob("*.yml") if p.stem.lower() == "orders")
    assert len(candidates) == 1, [str(p) for p in models_dir.rglob("*")]
    data = parse_yaml(candidates[0].read_text(encoding="utf-8"))
    assert isinstance(data, dict)
    entities = data.get("entities") or []
    orders = [e for e in entities if isinstance(e, dict) and str(e.get("name")).lower() == "orders"]
    assert len(orders) == 1, data
    columns = orders[0].get("columns") or []
    assert [c.get("name") for c in columns] == ["id", "status", "note", "token"]

    by_name = {c["name"]: c for c in columns}
    status = by_name["status"]
    assert status.get("type") == "string"
    assert status.get("accepted_values") == ["new", "paid"]
    assert status.get("default") == "'new'"

    token = by_name["token"]
    assert token.get("default") == {"sql": "gen_random_uuid()"}

    rc2 = interop_task.main(list(argv))
    out2, err2 = capsys.readouterr()

    assert rc2 == 1, "stdout:\n" + out2 + "\nstderr:\n" + err2
    assert _is_in_order(expected_warnings, _warning_lines(err2)), err2