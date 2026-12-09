# hotdocs-criterion: sha256:35c94cf9dee69abc1ca7dfd44d768e71f99e4949ed5a3f84218936df23ad87f1
"""CS-REV-002: `dmt import ddl --dialect postgres` turns CREATE TABLE
statements for customer and orders (with a foreign key) into model files
that declare both entities, where orders declares a foreign key on
customer_id referencing ref('customer'), inline or under foreign_keys."""

from pathlib import Path

import interop_task


DDL = (
    "CREATE TABLE customer (\n"
    "    customer_id bigint PRIMARY KEY,\n"
    "    name varchar(100) NOT NULL\n"
    ");\n"
    "\n"
    "CREATE TABLE orders (\n"
    "    order_id bigint PRIMARY KEY,\n"
    "    customer_id bigint NOT NULL,\n"
    "    amount numeric(12,2),\n"
    "    CONSTRAINT orders_customer_fk FOREIGN KEY (customer_id)\n"
    "        REFERENCES customer (customer_id)\n"
    ");\n"
)


# ---------------------------------------------------------------------------
# Minimal YAML-subset reader (no third-party packages allowed).
# ---------------------------------------------------------------------------

class _ParseError(Exception):
    pass


def _strip_comment(text):
    quote = None
    i = 0
    while i < len(text):
        ch = text[i]
        if quote:
            if ch == quote:
                if quote == "'" and i + 1 < len(text) and text[i + 1] == "'":
                    i += 2
                    continue
                quote = None
            elif ch == "\\" and quote == '"':
                i += 2
                continue
        else:
            if ch in ("'", '"') and (i == 0 or text[i - 1] in " :[{,-"):
                quote = ch
            elif ch == "#" and (i == 0 or text[i - 1] in " \t"):
                return text[:i].rstrip()
        i += 1
    return text.rstrip()


def _lines(text):
    out = []
    for raw in text.splitlines():
        if not raw.strip():
            continue
        stripped = raw.strip()
        if stripped.startswith("#") or stripped in ("---", "..."):
            continue
        content = _strip_comment(raw.lstrip(" "))
        if not content:
            continue
        indent = len(raw) - len(raw.lstrip(" "))
        out.append([indent, content])
    return out


def _find_key_colon(content):
    quote = None
    depth = 0
    i = 0
    while i < len(content):
        ch = content[i]
        if quote:
            if ch == quote:
                if quote == "'" and i + 1 < len(content) and content[i + 1] == "'":
                    i += 2
                    continue
                quote = None
            elif ch == "\\" and quote == '"':
                i += 2
                continue
        else:
            if ch in ("'", '"') and i == 0:
                quote = ch
            elif ch in "[{":
                depth += 1
            elif ch in "]}":
                depth -= 1
            elif ch == ":" and depth == 0 and (i + 1 == len(content) or content[i + 1] in " \t"):
                return i
        i += 1
    return -1


def _is_seq_item(content):
    return content == "-" or content.startswith("- ")


def _is_map_line(content):
    if content[0] in "[{":
        return False
    return _find_key_colon(content) >= 0


def _unquote(s):
    s = s.strip()
    if len(s) >= 2 and s[0] == "'" and s[-1] == "'":
        return s[1:-1].replace("''", "'")
    if len(s) >= 2 and s[0] == '"' and s[-1] == '"':
        body = s[1:-1]
        out = []
        i = 0
        while i < len(body):
            ch = body[i]
            if ch == "\\" and i + 1 < len(body):
                nxt = body[i + 1]
                out.append({"n": "\n", "t": "\t", '"': '"', "\\": "\\"}.get(nxt, nxt))
                i += 2
                continue
            out.append(ch)
            i += 1
        return "".join(out)
    return s


def _scalar(s):
    s = s.strip()
    if s and s[0] in "'\"":
        return _unquote(s)
    low = s.lower()
    if low == "true":
        return True
    if low == "false":
        return False
    if low in ("null", "~", ""):
        return None
    return s


class _Flow:
    def __init__(self, text):
        self.text = text
        self.pos = 0

    def ws(self):
        while self.pos < len(self.text) and self.text[self.pos] in " \t":
            self.pos += 1

    def peek(self):
        self.ws()
        return self.text[self.pos] if self.pos < len(self.text) else ""

    def value(self):
        ch = self.peek()
        if ch == "[":
            self.pos += 1
            items = []
            if self.peek() == "]":
                self.pos += 1
                return items
            while True:
                items.append(self.value())
                ch = self.peek()
                if ch == ",":
                    self.pos += 1
                    if self.peek() == "]":
                        self.pos += 1
                        return items
                    continue
                if ch == "]":
                    self.pos += 1
                    return items
                raise _ParseError("bad flow sequence: " + self.text)
        if ch == "{":
            self.pos += 1
            result = {}
            if self.peek() == "}":
                self.pos += 1
                return result
            while True:
                key = self.atom(stop=":,}")
                if self.peek() != ":":
                    raise _ParseError("bad flow mapping: " + self.text)
                self.pos += 1
                result[key] = self.value()
                ch = self.peek()
                if ch == ",":
                    self.pos += 1
                    if self.peek() == "}":
                        self.pos += 1
                        return result
                    continue
                if ch == "}":
                    self.pos += 1
                    return result
                raise _ParseError("bad flow mapping: " + self.text)
        return self.atom(stop=",]}")

    def atom(self, stop):
        self.ws()
        if self.pos < len(self.text) and self.text[self.pos] in "'\"":
            q = self.text[self.pos]
            start = self.pos
            self.pos += 1
            while self.pos < len(self.text):
                ch = self.text[self.pos]
                if q == '"' and ch == "\\":
                    self.pos += 2
                    continue
                if ch == q:
                    if q == "'" and self.pos + 1 < len(self.text) and self.text[self.pos + 1] == "'":
                        self.pos += 2
                        continue
                    self.pos += 1
                    return _unquote(self.text[start:self.pos])
                self.pos += 1
            raise _ParseError("unterminated quote: " + self.text)
        start = self.pos
        depth = 0
        while self.pos < len(self.text):
            ch = self.text[self.pos]
            if ch == "(":
                depth += 1
            elif ch == ")":
                depth -= 1
            elif depth <= 0 and ch in stop:
                if ch != ":" or self.pos + 1 >= len(self.text) or self.text[self.pos + 1] in " \t":
                    break
            self.pos += 1
        return _scalar(self.text[start:self.pos])


def _parse_value(s):
    s = s.strip()
    if s and s[0] in "[{":
        flow = _Flow(s)
        value = flow.value()
        if flow.peek() != "":
            raise _ParseError("trailing text in flow value: " + s)
        return value
    return _scalar(s)


def _parse_block_scalar(lines, i, ind):
    parts = []
    while i < len(lines) and lines[i][0] > ind:
        parts.append(lines[i][1])
        i += 1
    return "\n".join(parts), i


def _parse_block(lines, i, ind):
    if _is_seq_item(lines[i][1]):
        return _parse_seq(lines, i, ind)
    return _parse_map(lines, i, ind)


def _parse_seq(lines, i, ind):
    items = []
    while i < len(lines) and lines[i][0] == ind and _is_seq_item(lines[i][1]):
        content = lines[i][1]
        rest = content[1:].lstrip(" ")
        if not rest:
            if i + 1 < len(lines) and lines[i + 1][0] > ind:
                value, i = _parse_block(lines, i + 1, lines[i + 1][0])
            else:
                value, i = None, i + 1
            items.append(value)
            continue
        if _is_seq_item(rest) or _is_map_line(rest):
            new_ind = ind + (len(content) - len(rest))
            lines[i] = [new_ind, rest]
            value, i = _parse_block(lines, i, new_ind)
            items.append(value)
            continue
        items.append(_parse_value(rest))
        i += 1
    return items, i


def _parse_map(lines, i, ind):
    result = {}
    while i < len(lines) and lines[i][0] == ind and not _is_seq_item(lines[i][1]):
        content = lines[i][1]
        colon = _find_key_colon(content)
        if colon < 0:
            raise _ParseError("expected a mapping key: " + content)
        key = _scalar(content[:colon])
        rest = content[colon + 1:].strip()
        if not rest:
            nxt = lines[i + 1] if i + 1 < len(lines) else None
            if nxt is not None and (nxt[0] > ind or (nxt[0] == ind and _is_seq_item(nxt[1]))):
                value, i = _parse_block(lines, i + 1, nxt[0])
            else:
                value, i = None, i + 1
        elif rest[0] in "|>":
            value, i = _parse_block_scalar(lines, i + 1, ind)
        else:
            value = _parse_value(rest)
            i += 1
        result[key] = value
    return result, i


def parse_yaml(text):
    lines = _lines(text)
    if not lines:
        return None
    value, i = _parse_block(lines, 0, lines[0][0])
    if i != len(lines):
        raise _ParseError("unparsed text from line: " + lines[i][1])
    return value


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def norm_ref(value):
    if not isinstance(value, str):
        return None
    return "".join(value.split()).replace('"', "'").lower()


EXPECTED_REF = "ref('customer')"


def as_list(value):
    if value is None:
        return []
    if isinstance(value, list):
        return value
    return [value]


def column_names(value):
    return [str(c).lower() for c in as_list(value)]


def orders_declares_fk(entity):
    for column in as_list(entity.get("columns")):
        if not isinstance(column, dict):
            continue
        if str(column.get("name", "")).lower() == "customer_id" and norm_ref(column.get("references")) == EXPECTED_REF:
            return True
    for fk in as_list(entity.get("foreign_keys")):
        if not isinstance(fk, dict):
            continue
        if column_names(fk.get("columns")) == ["customer_id"] and norm_ref(fk.get("references")) == EXPECTED_REF:
            return True
    return False


def write_project(project):
    (project / "dmt_project.yml").write_text("name: shop\nconfig-version: 1\n")
    (project / "profiles.yml").write_text(
        "shop:\n"
        "  target: dev\n"
        "  outputs:\n"
        "    dev:\n"
        "      type: duckdb\n"
        "      path: " + repr(str(project / "dev.duckdb")) + "\n"
        "      schema: main\n"
    )


# ---------------------------------------------------------------------------
# Test
# ---------------------------------------------------------------------------

def test_cs_rev_002_import_ddl_declares_entities_and_foreign_key(tmp_path, capsys):
    project = tmp_path / "project"
    project.mkdir()
    write_project(project)

    ddl_dir = tmp_path / "ddl"
    ddl_dir.mkdir()
    ddl_file = ddl_dir / "shop.sql"
    ddl_file.write_text(DDL)

    code = interop_task.main([
        "import", "ddl",
        "--dialect", "postgres",
        str(ddl_file),
        "--out", "models/imported",
        "--project-dir", str(project),
        "--profiles-dir", str(project),
    ])
    captured = capsys.readouterr()
    assert code == 0, "import ddl failed (" + repr(code) + "):\n" + captured.out + captured.err

    out_dir = project / "models" / "imported"
    assert out_dir.is_dir(), "no output directory written"
    files = sorted(
        p for p in out_dir.rglob("*") if p.is_file() and p.suffix in (".yml", ".yaml")
    )
    assert files, "no model files written under models/imported"

    texts = {p: p.read_text() for p in files}
    dump = "\n".join("# " + str(p) + "\n" + t for p, t in texts.items())

    entities = {}
    parse_failed = []
    for path, text in texts.items():
        try:
            doc = parse_yaml(text)
        except _ParseError:
            parse_failed.append(path)
            continue
        if isinstance(doc, dict):
            for entity in as_list(doc.get("entities")):
                if isinstance(entity, dict) and entity.get("name") is not None:
                    entities[str(entity["name"]).lower()] = (entity, path)

    if not parse_failed:
        assert "customer" in entities, "entity customer not declared:\n" + dump
        assert "orders" in entities, "entity orders not declared:\n" + dump
        orders, _ = entities["orders"]
        assert orders_declares_fk(orders), (
            "orders does not declare a foreign key on customer_id referencing "
            "ref('customer'):\n" + dump
        )
        return

    # Fallback for YAML beyond the reader's subset: textual checks.
    flat = {p: "".join(t.split()).replace('"', "'") for p, t in texts.items()}
    all_flat = "\n".join(flat.values())
    assert "name:customer" in all_flat or "name:'customer'" in all_flat, (
        "entity customer not declared:\n" + dump
    )
    orders_files = [
        p for p, t in flat.items() if "name:orders" in t or "name:'orders'" in t
    ]
    assert orders_files, "entity orders not declared:\n" + dump
    assert any(
        "customer_id" in flat[p] and EXPECTED_REF in flat[p].lower() for p in orders_files
    ), (
        "orders does not declare a foreign key on customer_id referencing "
        "ref('customer'):\n" + dump
    )