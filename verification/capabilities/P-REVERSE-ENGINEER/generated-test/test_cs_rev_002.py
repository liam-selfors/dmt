# hotdocs-criterion: sha256:e85fb086da4f488708636919b3091ee6e374d662cae2e4b907860f542e3f49f1
"""CS-REV-002: `dmt import ddl --dialect postgres <file> --out models/imported`
writes model files declaring customer and orders, with orders declaring a
foreign key on customer_id that references ref('customer'), either inline on
the column or as an entry of its foreign_keys list."""

import os

import catalog_introspector  # noqa: F401
import connectors  # noqa: F401
import ddl_importer  # noqa: F401
import diff_engine  # noqa: F401
import interop_task
import reverse_engineer  # noqa: F401


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


# ---------------------------------------------------------------------------
# A small YAML reader (no third-party packages): block mappings, block
# sequences, flow collections, quoted and plain scalars, block scalars.
# ---------------------------------------------------------------------------

def _strip_comment(line):
    in_single = False
    in_double = False
    for idx, ch in enumerate(line):
        if ch == "'" and not in_double:
            in_single = not in_single
        elif ch == '"' and not in_single:
            in_double = not in_double
        elif ch == "#" and not in_single and not in_double:
            if idx == 0 or line[idx - 1] in (" ", "\t"):
                return line[:idx]
    return line


def _lines(text):
    out = []
    for raw in text.splitlines():
        s = _strip_comment(raw).rstrip()
        if not s.strip():
            continue
        stripped = s.strip()
        if stripped in ("---", "..."):
            continue
        if stripped.startswith("--- "):
            stripped = stripped[4:].strip()
        ind = len(s) - len(s.lstrip(" "))
        out.append([ind, stripped])
    return out


def _is_seq(content):
    return content == "-" or content.startswith("- ")


def _bracket_depth(text):
    depth = 0
    in_single = False
    in_double = False
    for ch in text:
        if ch == "'" and not in_double:
            in_single = not in_single
        elif ch == '"' and not in_single:
            in_double = not in_double
        elif not in_single and not in_double:
            if ch in "[{":
                depth += 1
            elif ch in "]}":
                depth -= 1
    return depth


class _Flow:
    def __init__(self, text):
        self.s = text
        self.p = 0

    def ws(self):
        while self.p < len(self.s) and self.s[self.p] in " \t\r\n":
            self.p += 1

    def peek(self):
        self.ws()
        return self.s[self.p] if self.p < len(self.s) else ""

    def value(self, stop_colon=False):
        ch = self.peek()
        if ch == "[":
            self.p += 1
            items = []
            while True:
                c = self.peek()
                if c == "]":
                    self.p += 1
                    return items
                if c == "":
                    return items
                items.append(self.value())
                c = self.peek()
                if c == ",":
                    self.p += 1
        if ch == "{":
            self.p += 1
            result = {}
            while True:
                c = self.peek()
                if c == "}":
                    self.p += 1
                    return result
                if c == "":
                    return result
                key = self.value(stop_colon=True)
                c = self.peek()
                val = None
                if c == ":":
                    self.p += 1
                    c = self.peek()
                    if c not in (",", "}"):
                        val = self.value()
                result[key] = val
                c = self.peek()
                if c == ",":
                    self.p += 1
        if ch == "'" or ch == '"':
            text, end = _read_quoted(self.s, self.p)
            self.p = end
            return text
        start = self.p
        while self.p < len(self.s):
            c = self.s[self.p]
            if c in ",]}":
                break
            if stop_colon and c == ":":
                nxt = self.s[self.p + 1] if self.p + 1 < len(self.s) else " "
                if nxt in " ,}]\t":
                    break
            self.p += 1
        return _plain(self.s[start:self.p].strip())


def _read_quoted(s, p):
    quote = s[p]
    p += 1
    buf = []
    while p < len(s):
        c = s[p]
        if quote == "'":
            if c == "'":
                if p + 1 < len(s) and s[p + 1] == "'":
                    buf.append("'")
                    p += 2
                    continue
                return "".join(buf), p + 1
            buf.append(c)
            p += 1
        else:
            if c == "\\" and p + 1 < len(s):
                n = s[p + 1]
                buf.append({"n": "\n", "t": "\t", '"': '"', "\\": "\\", "/": "/"}.get(n, n))
                p += 2
                continue
            if c == '"':
                return "".join(buf), p + 1
            buf.append(c)
            p += 1
    return "".join(buf), p


def _plain(text):
    if text in ("", "~", "null", "Null", "NULL"):
        return None
    if text in ("true", "True", "TRUE"):
        return True
    if text in ("false", "False", "FALSE"):
        return False
    try:
        return int(text)
    except ValueError:
        return text


def _scalar(text):
    text = text.strip()
    if text.startswith("[") or text.startswith("{"):
        return _Flow(text).value()
    if text.startswith("'") or text.startswith('"'):
        val, _ = _read_quoted(text, 0)
        return val
    return _plain(text)


def _split_key(content):
    in_single = False
    in_double = False
    if content.startswith("[") or content.startswith("{"):
        return None
    for idx, ch in enumerate(content):
        if ch == "'" and not in_double:
            in_single = not in_single
        elif ch == '"' and not in_single:
            in_double = not in_double
        elif ch == ":" and not in_single and not in_double:
            if idx + 1 == len(content) or content[idx + 1] in (" ", "\t"):
                return content[:idx], content[idx + 1:].strip()
    return None


def _parse_block(lines, i, ind):
    if _is_seq(lines[i][1]):
        return _parse_seq(lines, i, ind)
    return _parse_map(lines, i, ind)


def _parse_seq(lines, i, ind):
    items = []
    n = len(lines)
    while i < n and lines[i][0] == ind and _is_seq(lines[i][1]):
        content = lines[i][1]
        rest = content[1:].lstrip()
        if rest == "":
            i += 1
            if i < n and lines[i][0] > ind:
                val, i = _parse_block(lines, i, lines[i][0])
            else:
                val = None
            items.append(val)
            continue
        offset = ind + (len(content) - len(rest))
        lines[i] = [offset, rest]
        if _is_seq(rest) or _split_key(rest) is not None:
            val, i = _parse_block(lines, i, offset)
        else:
            val, i = _inline_value(lines, i, offset, rest)
        items.append(val)
    return items, i


def _inline_value(lines, i, ind, rest):
    n = len(lines)
    text = rest
    i += 1
    if text in ("|", "|-", "|+", ">", ">-", ">+"):
        parts = []
        while i < n and lines[i][0] > ind:
            parts.append(lines[i][1])
            i += 1
        joiner = "\n" if text.startswith("|") else " "
        return joiner.join(parts), i
    if text.startswith("[") or text.startswith("{"):
        while _bracket_depth(text) > 0 and i < n:
            text = text + " " + lines[i][1]
            i += 1
        return _scalar(text), i
    while i < n and lines[i][0] > ind and not _is_seq(lines[i][1]):
        text = text + " " + lines[i][1]
        i += 1
    return _scalar(text), i


def _parse_map(lines, i, ind):
    result = {}
    n = len(lines)
    while i < n and lines[i][0] == ind and not _is_seq(lines[i][1]):
        content = lines[i][1]
        split = _split_key(content)
        if split is None:
            if not result:
                return _inline_value(lines, i, ind, content)
            i += 1
            continue
        key_text, rest = split
        key = _scalar(key_text)
        if rest:
            val, i = _inline_value(lines, i, ind, rest)
        else:
            i += 1
            if i < n and (lines[i][0] > ind or (lines[i][0] == ind and _is_seq(lines[i][1]))):
                val, i = _parse_block(lines, i, lines[i][0])
            else:
                val = None
        result[key] = val
    return result, i


def parse_yaml(text):
    lines = _lines(text)
    if not lines:
        return None
    val, _ = _parse_block(lines, 0, lines[0][0])
    return val


# ---------------------------------------------------------------------------
# The scenario
# ---------------------------------------------------------------------------

DDL = (
    "CREATE TABLE customer (\n"
    "    id BIGINT PRIMARY KEY,\n"
    "    name VARCHAR(100) NOT NULL\n"
    ");\n"
    "\n"
    "CREATE TABLE orders (\n"
    "    id BIGINT PRIMARY KEY,\n"
    "    customer_id BIGINT NOT NULL,\n"
    "    amount NUMERIC(12,2),\n"
    "    CONSTRAINT orders_customer_fk FOREIGN KEY (customer_id) REFERENCES customer (id)\n"
    ");\n"
)


def _write_project(project):
    (project / "dmt_project.yml").write_text("name: shop\nconfig-version: 1\n")
    db_path = str(project / "dev.duckdb")
    profiles = (
        "shop:\n"
        "  target: dev\n"
        "  outputs:\n"
        "    dev:\n"
        "      type: duckdb\n"
        "      path: " + repr(db_path) + "\n"
        "      schema: main\n"
    )
    (project / "profiles.yml").write_text(profiles)


def _norm_ref(value):
    if not isinstance(value, str):
        return None
    return "".join(value.split()).replace('"', "'")


def _as_list(value):
    if value is None:
        return []
    if isinstance(value, list):
        return value
    return [value]


def test_cs_rev_002_import_ddl_declares_entities_and_foreign_key(tmp_path, monkeypatch, capsys):
    project = tmp_path / "project"
    project.mkdir()
    _write_project(project)
    ddl_file = tmp_path / "shop.sql"
    ddl_file.write_text(DDL)
    monkeypatch.chdir(project)

    code = interop_task.main([
        "import", "ddl",
        "--dialect", "postgres",
        str(ddl_file),
        "--out", "models/imported",
        "--project-dir", str(project),
        "--profiles-dir", str(project),
    ])
    captured = capsys.readouterr()
    assert code == 0, "import ddl exited " + repr(code) + "\nstdout:\n" + captured.out + "\nstderr:\n" + captured.err

    out_dir = project / "models" / "imported"
    assert out_dir.is_dir(), "no output directory at " + str(out_dir)

    files = []
    for root, _dirs, names in os.walk(str(out_dir)):
        for name in names:
            if name.endswith(".yml") or name.endswith(".yaml"):
                files.append(os.path.join(root, name))
    assert files, "no model files written under " + str(out_dir)

    entities = {}
    for path in sorted(files):
        with open(path, "r", encoding="utf-8") as handle:
            text = handle.read()
        doc = parse_yaml(text)
        assert isinstance(doc, dict), "model file is not a mapping: " + path + "\n" + text
        for entity in _as_list(doc.get("entities")):
            if isinstance(entity, dict) and isinstance(entity.get("name"), str):
                entities[entity["name"].lower()] = entity

    assert "customer" in entities, "customer not declared; entities: " + repr(sorted(entities))
    assert "orders" in entities, "orders not declared; entities: " + repr(sorted(entities))

    orders = entities["orders"]
    expected = "ref('customer')"

    inline = False
    for column in _as_list(orders.get("columns")):
        if not isinstance(column, dict):
            continue
        name = column.get("name")
        if isinstance(name, str) and name.lower() == "customer_id":
            if _norm_ref(column.get("references")) == expected:
                inline = True

    listed = False
    for fk in _as_list(orders.get("foreign_keys")):
        if not isinstance(fk, dict):
            continue
        cols = [c.lower() for c in _as_list(fk.get("columns")) if isinstance(c, str)]
        if cols == ["customer_id"] and _norm_ref(fk.get("references")) == expected:
            listed = True

    assert inline or listed, (
        "orders declares no foreign key on customer_id referencing ref('customer'): "
        + repr(orders)
    )