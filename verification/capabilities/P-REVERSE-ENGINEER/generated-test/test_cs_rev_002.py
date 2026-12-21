# hotdocs-criterion: sha256:82fda5ae84990d2e1c516bffb8e11c17d8bc2ffe8eb539d2eed9bd451cb08ab9
"""CS-REV-002: DDL import writes model files declaring customer and orders,
with orders holding a foreign key on customer_id that references
ref('customer'), inline on the column or in its foreign_keys list."""

import os
import re

import catalog_introspector  # noqa: F401
import connectors  # noqa: F401
import ddl_importer  # noqa: F401
import diff_engine  # noqa: F401
import interop_task
import reverse_engineer  # noqa: F401


# ---------------------------------------------------------------------------
# Minimal YAML subset reader (no third-party packages allowed)
# ---------------------------------------------------------------------------

def _strip_comment(text):
    out = []
    quote = None
    i = 0
    while i < len(text):
        ch = text[i]
        if quote:
            out.append(ch)
            if ch == quote:
                if quote == "'" and i + 1 < len(text) and text[i + 1] == "'":
                    out.append("'")
                    i += 2
                    continue
                quote = None
            elif ch == "\\" and quote == '"' and i + 1 < len(text):
                out.append(text[i + 1])
                i += 2
                continue
        else:
            if ch in ("'", '"'):
                quote = ch
                out.append(ch)
            elif ch == "#" and (i == 0 or text[i - 1] in " \t"):
                break
            else:
                out.append(ch)
        i += 1
    return "".join(out).rstrip()


def _prepare_lines(text):
    lines = []
    for raw in text.splitlines():
        if raw.strip() in ("---", "..."):
            continue
        stripped = _strip_comment(raw)
        if not stripped.strip():
            lines.append(None)
            continue
        indent = len(stripped) - len(stripped.lstrip(" "))
        lines.append([indent, stripped.strip(), raw])
    return lines


def _plain_scalar(text):
    t = text.strip()
    low = t.lower()
    if low in ("true", "yes"):
        return True
    if low in ("false", "no"):
        return False
    if low in ("null", "~", ""):
        return None
    if re.fullmatch(r"-?\d+", t):
        return int(t)
    return t


def _parse_quoted(text, pos):
    q = text[pos]
    pos += 1
    out = []
    while pos < len(text):
        ch = text[pos]
        if q == "'":
            if ch == "'":
                if pos + 1 < len(text) and text[pos + 1] == "'":
                    out.append("'")
                    pos += 2
                    continue
                return "".join(out), pos + 1
            out.append(ch)
            pos += 1
        else:
            if ch == "\\" and pos + 1 < len(text):
                nxt = text[pos + 1]
                out.append({"n": "\n", "t": "\t", '"': '"', "\\": "\\"}.get(nxt, nxt))
                pos += 2
                continue
            if ch == '"':
                return "".join(out), pos + 1
            out.append(ch)
            pos += 1
    return "".join(out), pos


def _skip_ws(text, pos):
    while pos < len(text) and text[pos] in " \t\r\n":
        pos += 1
    return pos


def _parse_flow(text, pos):
    pos = _skip_ws(text, pos)
    if pos >= len(text):
        return None, pos
    ch = text[pos]
    if ch == "[":
        items = []
        pos += 1
        while True:
            pos = _skip_ws(text, pos)
            if pos < len(text) and text[pos] == "]":
                return items, pos + 1
            if pos >= len(text):
                return items, pos
            val, pos = _parse_flow(text, pos)
            items.append(val)
            pos = _skip_ws(text, pos)
            if pos < len(text) and text[pos] == ",":
                pos += 1
    if ch == "{":
        result = {}
        pos += 1
        while True:
            pos = _skip_ws(text, pos)
            if pos < len(text) and text[pos] == "}":
                return result, pos + 1
            if pos >= len(text):
                return result, pos
            if text[pos] in ("'", '"'):
                key, pos = _parse_quoted(text, pos)
            else:
                start = pos
                while pos < len(text) and text[pos] not in ":,}":
                    pos += 1
                key = text[start:pos].strip()
            pos = _skip_ws(text, pos)
            val = None
            if pos < len(text) and text[pos] == ":":
                pos += 1
                val, pos = _parse_flow(text, pos)
            result[key] = val
            pos = _skip_ws(text, pos)
            if pos < len(text) and text[pos] == ",":
                pos += 1
    if ch in ("'", '"'):
        return _parse_quoted(text, pos)
    start = pos
    depth = 0
    while pos < len(text):
        c = text[pos]
        if c == "(":
            depth += 1
        elif c == ")":
            depth -= 1
        elif depth <= 0 and c in ",]}":
            break
        pos += 1
    return _plain_scalar(text[start:pos]), pos


def _parse_value_text(text):
    t = text.strip()
    if not t:
        return None
    if t[0] in ("'", '"'):
        val, pos = _parse_quoted(t, 0)
        if not t[pos:].strip():
            return val
        return t
    if t[0] in "[{":
        val, _ = _parse_flow(t, 0)
        return val
    return _plain_scalar(t)


def _split_key(text):
    if text[0] in ("'", '"'):
        key, pos = _parse_quoted(text, 0)
        rest = text[pos:].lstrip()
        if rest.startswith(":"):
            return key, rest[1:].strip()
        return None, None
    quote = None
    for idx, ch in enumerate(text):
        if quote:
            if ch == quote:
                quote = None
            continue
        if ch in ("'", '"'):
            quote = ch
            continue
        if ch == ":" and (idx + 1 == len(text) or text[idx + 1] in " \t"):
            return text[:idx].strip(), text[idx + 1:].strip()
    return None, None


def _next_index(lines, i):
    while i < len(lines) and lines[i] is None:
        i += 1
    return i


def _is_seq_item(text):
    return text == "-" or text.startswith("- ")


def _parse_block(lines, i, indent):
    i = _next_index(lines, i)
    if i >= len(lines):
        return None, i
    if _is_seq_item(lines[i][1]):
        return _parse_seq(lines, i, lines[i][0])
    return _parse_map(lines, i, lines[i][0])


def _collect_flow(lines, i, value):
    def balance(s):
        return s.count("[") + s.count("{") - s.count("]") - s.count("}")
    while balance(value) > 0 and i + 1 < len(lines):
        i += 1
        if lines[i] is not None:
            value = value + " " + lines[i][1]
    return value, i


def _parse_seq(lines, i, indent):
    items = []
    while True:
        i = _next_index(lines, i)
        if i >= len(lines):
            break
        ind, text, raw = lines[i]
        if ind != indent or not _is_seq_item(text):
            break
        rest = text[1:].lstrip()
        if not rest:
            j = _next_index(lines, i + 1)
            if j < len(lines) and lines[j][0] > indent:
                val, i = _parse_block(lines, j, lines[j][0])
            else:
                val, i = None, i + 1
            items.append(val)
            continue
        offset = indent + (len(text) - len(rest))
        key, _ = _split_key(rest) if rest[0] not in "[{" else (None, None)
        if _is_seq_item(rest) or key is not None:
            lines[i] = [offset, rest, raw]
            val, i = _parse_block(lines, i, offset)
            items.append(val)
        else:
            value_text = rest
            if rest[0] in "[{":
                value_text, i = _collect_flow(lines, i, rest)
            items.append(_parse_value_text(value_text))
            i += 1
    return items, i


def _parse_map(lines, i, indent):
    result = {}
    while True:
        i = _next_index(lines, i)
        if i >= len(lines):
            break
        ind, text, raw = lines[i]
        if ind != indent or _is_seq_item(text):
            break
        key, value = _split_key(text)
        if key is None:
            i += 1
            continue
        if value == "":
            j = _next_index(lines, i + 1)
            if j < len(lines) and lines[j][0] > indent:
                result[key], i = _parse_block(lines, j, lines[j][0])
            elif j < len(lines) and lines[j][0] == indent and _is_seq_item(lines[j][1]):
                result[key], i = _parse_seq(lines, j, indent)
            else:
                result[key] = None
                i += 1
        elif value[0] in "|>":
            parts = []
            i += 1
            while i < len(lines) and (lines[i] is None or lines[i][0] > indent):
                if lines[i] is not None:
                    parts.append(lines[i][2].strip())
                i += 1
            joiner = "\n" if value[0] == "|" else " "
            result[key] = joiner.join(parts)
        else:
            if value[0] in "[{":
                value, i = _collect_flow(lines, i, value)
            result[key] = _parse_value_text(value)
            i += 1
    return result, i


def parse_yaml(text):
    lines = _prepare_lines(text)
    value, _ = _parse_block(lines, 0, 0)
    return value


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _norm_ref(value):
    if not isinstance(value, str):
        return None
    return re.sub(r"\s+", "", value).replace('"', "'")


def _is_customer_ref(value):
    return _norm_ref(value) == "ref('customer')"


def _as_list(value):
    if value is None:
        return []
    if isinstance(value, list):
        return value
    return [value]


def _write_project(project):
    with open(os.path.join(project, "dmt_project.yml"), "w") as fh:
        fh.write("name: shop\nconfig-version: 1\n")
    db_path = os.path.join(project, "dev.duckdb")
    profiles = (
        "shop:\n"
        "  target: dev\n"
        "  outputs:\n"
        "    dev:\n"
        "      type: duckdb\n"
        "      path: " + repr(db_path) + "\n"
        "      schema: main\n"
    )
    with open(os.path.join(project, "profiles.yml"), "w") as fh:
        fh.write(profiles)


DDL = (
    "CREATE TABLE customer (\n"
    "    customer_id bigint NOT NULL,\n"
    "    name varchar(100) NOT NULL,\n"
    "    CONSTRAINT customer_pkey PRIMARY KEY (customer_id)\n"
    ");\n"
    "\n"
    "CREATE TABLE orders (\n"
    "    order_id bigint NOT NULL,\n"
    "    customer_id bigint NOT NULL,\n"
    "    amount numeric(12,2),\n"
    "    CONSTRAINT orders_pkey PRIMARY KEY (order_id),\n"
    "    CONSTRAINT orders_customer_id_fkey FOREIGN KEY (customer_id)\n"
    "        REFERENCES customer (customer_id)\n"
    ");\n"
)


def test_cs_rev_002_ddl_import_declares_entities_and_foreign_key(tmp_path):
    project = tmp_path / "project"
    project.mkdir()
    _write_project(str(project))

    ddl_file = tmp_path / "schema.sql"
    ddl_file.write_text(DDL)

    argv = [
        "import", "ddl",
        "--dialect", "postgres",
        str(ddl_file),
        "--out", "models/imported",
        "--project-dir", str(project),
        "--profiles-dir", str(project),
    ]
    rc = interop_task.main(argv)
    assert rc == 0, "dmt import ddl exited " + repr(rc)

    out_dir = project / "models" / "imported"
    assert out_dir.is_dir(), "no output directory written"

    files = sorted(
        p for p in out_dir.rglob("*")
        if p.is_file() and p.suffix in (".yml", ".yaml")
    )
    assert files, "no model files written"

    entities = {}
    for path in files:
        text = path.read_text()
        doc = parse_yaml(text)
        assert isinstance(doc, dict), "model file is not a mapping: " + str(path)
        for entity in _as_list(doc.get("entities")):
            if isinstance(entity, dict) and entity.get("name") is not None:
                entities[str(entity["name"]).lower()] = entity

    assert "customer" in entities, "customer not declared; got " + repr(sorted(entities))
    assert "orders" in entities, "orders not declared; got " + repr(sorted(entities))

    orders = entities["orders"]
    found = False

    for column in _as_list(orders.get("columns")):
        if not isinstance(column, dict):
            continue
        if str(column.get("name", "")).lower() == "customer_id":
            if _is_customer_ref(column.get("references")):
                found = True

    for fk in _as_list(orders.get("foreign_keys")):
        if not isinstance(fk, dict):
            continue
        cols = [str(c).lower() for c in _as_list(fk.get("columns"))]
        if cols == ["customer_id"] and _is_customer_ref(fk.get("references")):
            found = True

    assert found, (
        "orders declares no foreign key on customer_id referencing "
        "ref('customer'): " + repr(orders)
    )