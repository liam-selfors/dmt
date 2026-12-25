# hotdocs-criterion: sha256:2b1fdfa1fec38a37e04b52738f4440e9388eb9ad76ede32cedfc71bef767a8ba
"""CS-REV-002: DDL import writes model files declaring customer and orders,
with orders declaring a foreign key on customer_id to ref('customer')."""

import json
import os
import re

import catalog_introspector  # noqa: F401
import connectors  # noqa: F401
import ddl_importer  # noqa: F401
import diff_engine  # noqa: F401
import interop_task
import reverse_engineer  # noqa: F401


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


# ---------------------------------------------------------------------------
# A minimal YAML-subset reader (no third-party packages allowed).
# ---------------------------------------------------------------------------

def _quote_starts(prev):
    return prev is None or prev in " \t[{,:-"


def _strip_comment(line):
    out = []
    quote = None
    i = 0
    n = len(line)
    while i < n:
        c = line[i]
        if quote:
            out.append(c)
            if quote == "'" and c == "'":
                if i + 1 < n and line[i + 1] == "'":
                    out.append("'")
                    i += 2
                    continue
                quote = None
            elif quote == '"' and c == "\\":
                if i + 1 < n:
                    out.append(line[i + 1])
                    i += 2
                    continue
            elif quote == '"' and c == '"':
                quote = None
        else:
            if c == "#" and (i == 0 or line[i - 1] in " \t"):
                break
            prev = out[-1] if out else None
            if c in "'\"" and _quote_starts(prev):
                quote = c
            out.append(c)
        i += 1
    return "".join(out).rstrip()


def _indent_of(line):
    return len(line) - len(line.lstrip(" "))


def _prepare_lines(text):
    raw = text.splitlines()
    lines = []
    i = 0
    block_re = re.compile(r"^(.*(?::|-))\s+([|>])[-+0-9]*$")
    while i < len(raw):
        line = raw[i]
        stripped = _strip_comment(line)
        if stripped.strip() == "" or stripped.strip() in ("---", "..."):
            i += 1
            continue
        ind = _indent_of(stripped)
        content = stripped.strip()
        m = block_re.match(content)
        if m:
            style = m.group(2)
            i += 1
            body = []
            while i < len(raw) and (raw[i].strip() == "" or _indent_of(raw[i]) > ind):
                body.append(raw[i])
                i += 1
            while body and body[-1].strip() == "":
                body.pop()
            nonblank = [b for b in body if b.strip()]
            base = min((_indent_of(b) for b in nonblank), default=0)
            texts = [b[base:] if b.strip() else "" for b in body]
            if style == "|":
                value = "\n".join(texts) + "\n"
            else:
                value = " ".join(t for t in texts if t) + "\n"
            lines.append([ind, m.group(1) + " " + json.dumps(value)])
            continue
        lines.append([ind, content])
        i += 1
    return lines


def _is_seq(content):
    return content == "-" or content.startswith("- ")


def _split_key(content):
    quote = None
    depth = 0
    i = 0
    n = len(content)
    prev = None
    while i < n:
        c = content[i]
        if quote:
            if quote == "'" and c == "'":
                if i + 1 < n and content[i + 1] == "'":
                    i += 2
                    continue
                quote = None
            elif quote == '"' and c == "\\":
                i += 2
                continue
            elif quote == '"' and c == '"':
                quote = None
        else:
            if c in "'\"" and _quote_starts(prev):
                quote = c
            elif c in "[{":
                depth += 1
            elif c in "]}":
                depth -= 1
            elif c == ":" and depth == 0 and (i + 1 == n or content[i + 1] in " \t"):
                key = content[:i].strip()
                rest = content[i + 1:].strip()
                return _parse_scalar(key), rest
        prev = c
        i += 1
    return None


def _convert_plain(s):
    s = s.strip()
    if s in ("", "~", "null", "Null", "NULL"):
        return None
    if s in ("true", "True", "TRUE"):
        return True
    if s in ("false", "False", "FALSE"):
        return False
    if re.match(r"^[-+]?\d+$", s):
        return int(s)
    return s


def _read_quoted(s, i):
    q = s[i]
    i += 1
    out = []
    while i < len(s):
        c = s[i]
        if q == "'":
            if c == "'":
                if i + 1 < len(s) and s[i + 1] == "'":
                    out.append("'")
                    i += 2
                    continue
                return "".join(out), i + 1
            out.append(c)
            i += 1
        else:
            if c == "\\" and i + 1 < len(s):
                out.append(json.loads('"' + s[i:i + 2] + '"') if s[i + 1] != "'" else "'")
                i += 2
                continue
            if c == '"':
                return "".join(out), i + 1
            out.append(c)
            i += 1
    raise ValueError("unterminated quoted scalar: " + repr(s))


def _skip_ws(s, i):
    while i < len(s) and s[i] in " \t":
        i += 1
    return i


def _parse_flow(s, i, stops):
    i = _skip_ws(s, i)
    c = s[i]
    if c == "[":
        i += 1
        items = []
        while True:
            i = _skip_ws(s, i)
            if s[i] == "]":
                return items, i + 1
            val, i = _parse_flow(s, i, ",]")
            items.append(val)
            i = _skip_ws(s, i)
            if s[i] == ",":
                i += 1
    if c == "{":
        i += 1
        result = {}
        while True:
            i = _skip_ws(s, i)
            if s[i] == "}":
                return result, i + 1
            key, i = _parse_flow(s, i, ":,}")
            i = _skip_ws(s, i)
            val = None
            if s[i] == ":":
                i += 1
                val, i = _parse_flow(s, i, ",}")
            result[key] = val
            i = _skip_ws(s, i)
            if s[i] == ",":
                i += 1
    if c in "'\"":
        return _read_quoted(s, i)
    start = i
    while i < len(s):
        ch = s[i]
        if ch in stops and ch != ":":
            break
        if ch == ":" and ":" in stops and (i + 1 == len(s) or s[i + 1] in " \t,}]"):
            break
        i += 1
    return _convert_plain(s[start:i]), i


def _parse_scalar(s):
    s = s.strip()
    if s == "":
        return None
    if s[0] in "[{":
        val, _ = _parse_flow(s, 0, ",]}")
        return val
    if s[0] in "'\"":
        val, _ = _read_quoted(s, 0)
        return val
    return _convert_plain(s)


def _take_continuations(lines, idx, ind, rest):
    while idx < len(lines) and lines[idx][0] > ind:
        rest = rest + " " + lines[idx][1]
        idx += 1
    return rest, idx


def _parse_block(lines, idx):
    ind, content = lines[idx]
    if _is_seq(content):
        return _parse_seq(lines, idx, ind)
    if _split_key(content) is not None:
        return _parse_map(lines, idx, ind)
    rest, idx = _take_continuations(lines, idx + 1, ind, content)
    return _parse_scalar(rest), idx


def _parse_seq(lines, idx, ind):
    result = []
    while idx < len(lines) and lines[idx][0] == ind and _is_seq(lines[idx][1]):
        content = lines[idx][1]
        inner = content[1:].lstrip()
        if inner == "":
            idx += 1
            if idx < len(lines) and lines[idx][0] > ind:
                val, idx = _parse_block(lines, idx)
            else:
                val = None
        else:
            offset = len(content) - len(inner)
            lines[idx] = [ind + offset, inner]
            val, idx = _parse_block(lines, idx)
        result.append(val)
    return result, idx


def _parse_map(lines, idx, ind):
    result = {}
    while idx < len(lines) and lines[idx][0] == ind:
        content = lines[idx][1]
        if _is_seq(content):
            break
        kv = _split_key(content)
        if kv is None:
            raise ValueError("cannot parse YAML line: " + repr(content))
        key, rest = kv
        idx += 1
        if rest == "":
            if idx < len(lines) and lines[idx][0] > ind:
                val, idx = _parse_block(lines, idx)
            elif idx < len(lines) and lines[idx][0] == ind and _is_seq(lines[idx][1]):
                val, idx = _parse_seq(lines, idx, ind)
            else:
                val = None
        else:
            rest, idx = _take_continuations(lines, idx, ind, rest)
            val = _parse_scalar(rest)
        result[key] = val
    return result, idx


def parse_yaml(text):
    lines = _prepare_lines(text)
    if not lines:
        return None
    val, idx = _parse_block(lines, 0)
    if idx != len(lines):
        raise ValueError("unparsed YAML from line: " + repr(lines[idx][1]))
    return val


# ---------------------------------------------------------------------------
# The scenario
# ---------------------------------------------------------------------------

REF_CUSTOMER = re.compile(r"^\s*ref\(\s*['\"]customer['\"]\s*\)\s*$")

DDL = (
    "CREATE TABLE customer (\n"
    "    id BIGINT PRIMARY KEY,\n"
    "    email VARCHAR(320) NOT NULL\n"
    ");\n"
    "\n"
    "CREATE TABLE orders (\n"
    "    id BIGINT PRIMARY KEY,\n"
    "    customer_id BIGINT NOT NULL,\n"
    "    amount NUMERIC(12,2),\n"
    "    CONSTRAINT orders_customer_fk FOREIGN KEY (customer_id)"
    " REFERENCES customer (id)\n"
    ");\n"
)


def _write_project(project_dir):
    with open(os.path.join(project_dir, "dmt_project.yml"), "w") as fh:
        fh.write("name: shop\nconfig-version: 1\n")
    db_path = os.path.join(project_dir, "dev.duckdb")
    profiles = (
        "shop:\n"
        "  target: dev\n"
        "  outputs:\n"
        "    dev:\n"
        "      type: duckdb\n"
        "      path: " + json.dumps(db_path) + "\n"
        "      schema: main\n"
    )
    with open(os.path.join(project_dir, "profiles.yml"), "w") as fh:
        fh.write(profiles)


def _is_ref_customer(value):
    return isinstance(value, str) and REF_CUSTOMER.match(value) is not None


def _as_list(value):
    if value is None:
        return []
    if isinstance(value, list):
        return value
    return [value]


def test_cs_rev_002_ddl_import_declares_entities_and_foreign_key(tmp_path, capsys):
    project_dir = tmp_path / "project"
    project_dir.mkdir()
    _write_project(str(project_dir))

    ddl_dir = tmp_path / "ddl"
    ddl_dir.mkdir()
    ddl_file = ddl_dir / "schema.sql"
    ddl_file.write_text(DDL)

    code = interop_task.main([
        "import", "ddl",
        "--dialect", "postgres",
        str(ddl_file),
        "--out", "models/imported",
        "--project-dir", str(project_dir),
        "--profiles-dir", str(project_dir),
    ])
    captured = capsys.readouterr()
    assert code == 0, "import ddl exited " + repr(code) + "\nstdout:\n" + captured.out + "\nstderr:\n" + captured.err

    out_dir = project_dir / "models" / "imported"
    assert out_dir.is_dir(), "no output directory " + str(out_dir)

    model_files = sorted(
        p for p in out_dir.rglob("*") if p.is_file() and p.suffix in (".yml", ".yaml")
    )
    assert model_files, "no model files were written under " + str(out_dir)

    entities = {}
    for path in model_files:
        doc = parse_yaml(path.read_text())
        assert isinstance(doc, dict), "model file " + str(path) + " is not a mapping"
        for entity in _as_list(doc.get("entities")):
            assert isinstance(entity, dict), "entity in " + str(path) + " is not a mapping"
            name = entity.get("name")
            assert isinstance(name, str), "entity without a name in " + str(path)
            entities[name.lower()] = entity

    assert "customer" in entities, "customer not declared; entities: " + repr(sorted(entities))
    assert "orders" in entities, "orders not declared; entities: " + repr(sorted(entities))

    orders = entities["orders"]
    columns = _as_list(orders.get("columns"))
    column_names = [str(c.get("name")).lower() for c in columns if isinstance(c, dict)]
    assert "customer_id" in column_names, "orders has no customer_id column: " + repr(column_names)

    inline = False
    for col in columns:
        if isinstance(col, dict) and str(col.get("name")).lower() == "customer_id":
            if _is_ref_customer(col.get("references")):
                inline = True

    listed = False
    for fk in _as_list(orders.get("foreign_keys")):
        if not isinstance(fk, dict):
            continue
        fk_columns = [str(c).lower() for c in _as_list(fk.get("columns"))]
        if fk_columns == ["customer_id"] and _is_ref_customer(fk.get("references")):
            listed = True

    assert inline or listed, (
        "orders declares no foreign key on customer_id referencing ref('customer'); "
        "orders entity: " + repr(orders)
    )