# hotdocs-criterion: sha256:aa393005caf662e0a1ee309485ace219ed489816d5782b544d8974d8e1db6477
"""CS-REV-002: `dmt import ddl --dialect postgres <file> --out models/imported`
writes model files that declare customer and orders, and orders declares a
foreign key on customer_id that references ref('customer'), either inline on
the column or as an entry of its foreign_keys list."""

import json
import re
from pathlib import Path

import catalog_introspector  # noqa: F401
import connectors  # noqa: F401
import ddl_importer  # noqa: F401
import diff_engine  # noqa: F401
import interop_task
import reverse_engineer  # noqa: F401


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


# ---------------------------------------------------------------------------
# A small YAML-subset reader (block mappings / sequences, flow collections,
# quoted and plain scalars, block scalars). No third-party packages.
# ---------------------------------------------------------------------------

def _strip_comment(line):
    out = []
    quote = None
    i = 0
    while i < len(line):
        ch = line[i]
        if quote:
            out.append(ch)
            if quote == '"' and ch == "\\" and i + 1 < len(line):
                out.append(line[i + 1])
                i += 2
                continue
            if ch == quote:
                if quote == "'" and i + 1 < len(line) and line[i + 1] == "'":
                    out.append("'")
                    i += 2
                    continue
                quote = None
        else:
            if ch in ("'", '"'):
                prev = line[i - 1] if i > 0 else " "
                if prev in " \t[{,:-" or i == 0:
                    quote = ch
            if ch == "#" and (i == 0 or line[i - 1] in " \t"):
                break
            out.append(ch)
        i += 1
    return "".join(out).rstrip()


def _plain_scalar(text):
    t = text.strip()
    if t in ("", "~", "null", "Null", "NULL"):
        return None
    if t in ("true", "True", "TRUE"):
        return True
    if t in ("false", "False", "FALSE"):
        return False
    if re.fullmatch(r"[-+]?\d+", t):
        return int(t)
    if re.fullmatch(r"[-+]?\d+\.\d+", t):
        return float(t)
    return t


class _Flow:
    def __init__(self, text):
        self.s = text
        self.i = 0

    def ws(self):
        while self.i < len(self.s) and self.s[self.i] in " \t\r\n":
            self.i += 1

    def peek(self):
        self.ws()
        return self.s[self.i] if self.i < len(self.s) else ""

    def value(self, in_flow):
        c = self.peek()
        if c == "[":
            self.i += 1
            items = []
            while True:
                if self.peek() == "]":
                    self.i += 1
                    return items
                items.append(self.value(True))
                c = self.peek()
                if c == ",":
                    self.i += 1
                elif c == "]":
                    self.i += 1
                    return items
                else:
                    raise ValueError("bad flow sequence: " + self.s)
        if c == "{":
            self.i += 1
            result = {}
            while True:
                if self.peek() == "}":
                    self.i += 1
                    return result
                key = self.value(True)
                if self.peek() == ":":
                    self.i += 1
                    val = self.value(True)
                else:
                    val = None
                result[key] = val
                c = self.peek()
                if c == ",":
                    self.i += 1
                elif c == "}":
                    self.i += 1
                    return result
                else:
                    raise ValueError("bad flow mapping: " + self.s)
        if c == '"':
            self.i += 1
            out = []
            while self.i < len(self.s):
                ch = self.s[self.i]
                if ch == "\\" and self.i + 1 < len(self.s):
                    nxt = self.s[self.i + 1]
                    out.append({"n": "\n", "t": "\t", '"': '"', "\\": "\\", "/": "/"}.get(nxt, nxt))
                    self.i += 2
                    continue
                if ch == '"':
                    self.i += 1
                    return "".join(out)
                out.append(ch)
                self.i += 1
            raise ValueError("unterminated string")
        if c == "'":
            self.i += 1
            out = []
            while self.i < len(self.s):
                ch = self.s[self.i]
                if ch == "'":
                    if self.i + 1 < len(self.s) and self.s[self.i + 1] == "'":
                        out.append("'")
                        self.i += 2
                        continue
                    self.i += 1
                    return "".join(out)
                out.append(ch)
                self.i += 1
            raise ValueError("unterminated string")
        start = self.i
        depth = 0
        while self.i < len(self.s):
            ch = self.s[self.i]
            if in_flow:
                if ch == "(":
                    depth += 1
                elif ch == ")":
                    depth -= 1
                elif depth <= 0 and ch in ",]}":
                    break
                elif depth <= 0 and ch == ":" and (self.i + 1 >= len(self.s) or self.s[self.i + 1] in " ,]}"):
                    break
            self.i += 1
        return _plain_scalar(self.s[start:self.i])


def _inline(text):
    p = _Flow(text)
    val = p.value(False)
    return val


def _balanced(text):
    depth = 0
    quote = None
    for ch in text:
        if quote:
            if ch == quote:
                quote = None
            continue
        if ch in ("'", '"'):
            quote = ch
        elif ch in "[{":
            depth += 1
        elif ch in "]}":
            depth -= 1
    return depth <= 0


_KEY = re.compile(r"""^("(?:[^"\\]|\\.)*"|'(?:[^']|'')*'|[^\s'"\[\]{}#&*!|>%@`-][^:]*?|-[^\s:][^:]*?)\s*:(?:\s+(.*))?$""")


def _parse_block(lines, i, indent):
    ind, text = lines[i]
    if text == "-" or text.startswith("- "):
        seq = []
        while i < len(lines) and lines[i][0] == indent and (lines[i][1] == "-" or lines[i][1].startswith("- ")):
            text = lines[i][1]
            rest = text[1:].lstrip()
            if not rest:
                if i + 1 < len(lines) and lines[i + 1][0] > indent:
                    item, i = _parse_block(lines, i + 1, lines[i + 1][0])
                else:
                    item, i = None, i + 1
            else:
                new_indent = indent + (len(text) - len(rest))
                if _KEY.match(rest) and not rest.startswith(("[", "{", '"', "'")) or (
                    rest.startswith(('"', "'")) and _KEY.match(rest)
                ):
                    lines[i] = (new_indent, rest)
                    item, i = _parse_block(lines, i, new_indent)
                elif rest.startswith("- "):
                    lines[i] = (new_indent, rest)
                    item, i = _parse_block(lines, i, new_indent)
                else:
                    item, i = _scalar_value(lines, i, rest, indent)
            seq.append(item)
        return seq, i
    mapping = {}
    while i < len(lines) and lines[i][0] == indent and not (lines[i][1] == "-" or lines[i][1].startswith("- ")):
        text = lines[i][1]
        m = _KEY.match(text)
        if not m:
            raise ValueError("cannot parse line: " + repr(text))
        raw_key = m.group(1)
        key = _inline(raw_key) if raw_key[:1] in ("'", '"') else _plain_scalar(raw_key)
        rest = (m.group(2) or "").strip()
        if not rest:
            if i + 1 < len(lines) and (
                lines[i + 1][0] > indent
                or (lines[i + 1][0] == indent and (lines[i + 1][1] == "-" or lines[i + 1][1].startswith("- ")))
            ):
                val, i = _parse_block(lines, i + 1, lines[i + 1][0])
            else:
                val, i = None, i + 1
        else:
            val, i = _scalar_value(lines, i, rest, indent)
        mapping[key] = val
    return mapping, i


def _scalar_value(lines, i, rest, indent):
    if rest[:1] in ("|", ">"):
        block = []
        j = i + 1
        while j < len(lines) and lines[j][0] > indent:
            block.append(lines[j][1])
            j += 1
        sep = "\n" if rest[0] == "|" else " "
        return sep.join(block), j
    if rest[:1] in ("[", "{"):
        j = i
        while not _balanced(rest) and j + 1 < len(lines):
            j += 1
            rest = rest + " " + lines[j][1]
        return _inline(rest), j + 1
    if rest[:1] in ('"', "'") and not _balanced_quote(rest):
        j = i
        while not _balanced_quote(rest) and j + 1 < len(lines):
            j += 1
            rest = rest + " " + lines[j][1]
        return _inline(rest), j + 1
    # plain multi-line continuation
    j = i + 1
    while j < len(lines) and lines[j][0] > indent and not _KEY.match(lines[j][1]) and not lines[j][1].startswith("- "):
        rest = rest + " " + lines[j][1]
        j += 1
    return _inline(rest), j


def _balanced_quote(text):
    q = text[0]
    k = 1
    while k < len(text):
        ch = text[k]
        if q == '"' and ch == "\\":
            k += 2
            continue
        if ch == q:
            if q == "'" and k + 1 < len(text) and text[k + 1] == "'":
                k += 2
                continue
            return True
        k += 1
    return False


def parse_yaml(text):
    docs = []
    current = []
    for raw in text.splitlines():
        if raw.strip() in ("---", "..."):
            docs.append(current)
            current = []
            continue
        if raw.lstrip().startswith("%") and not current:
            continue
        line = _strip_comment(raw.replace("\t", "    "))
        if not line.strip():
            continue
        indent = len(line) - len(line.lstrip(" "))
        current.append((indent, line.strip()))
    docs.append(current)
    results = []
    for lines in docs:
        if not lines:
            continue
        value, _ = _parse_block(lines, 0, lines[0][0])
        results.append(value)
    return results


# ---------------------------------------------------------------------------
# The scenario
# ---------------------------------------------------------------------------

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
    "    CONSTRAINT fk_orders_customer FOREIGN KEY (customer_id) REFERENCES customer (id)\n"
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
        "      path: " + json.dumps(db_path) + "\n"
        "      schema: main\n"
    )
    (project / "profiles.yml").write_text(profiles)


def _is_ref_customer(value):
    if not isinstance(value, str):
        return False
    norm = value.replace('"', "'").replace(" ", "")
    return norm == "ref('customer')"


def _as_list(value):
    if value is None:
        return []
    if isinstance(value, list):
        return value
    return [value]


def test_cs_rev_002_import_ddl_writes_entities_and_foreign_key(tmp_path, capsys):
    project = tmp_path / "project"
    project.mkdir()
    _write_project(project)
    ddl_file = project / "schema.sql"
    ddl_file.write_text(DDL)

    argv = [
        "import",
        "ddl",
        "--dialect",
        "postgres",
        str(ddl_file),
        "--out",
        "models/imported",
        "--project-dir",
        str(project),
        "--profiles-dir",
        str(project),
    ]
    code = interop_task.main(argv)
    captured = capsys.readouterr()
    output = captured.out + captured.err
    assert code == 0, "import ddl exited " + repr(code) + ":\n" + output

    out_dir = project / "models" / "imported"
    assert out_dir.is_dir(), "no output directory written:\n" + output
    files = sorted(
        p for p in out_dir.rglob("*") if p.is_file() and p.suffix in (".yml", ".yaml")
    )
    assert files, "no model files written:\n" + output

    entities = {}
    for path in files:
        text = path.read_text()
        for doc in parse_yaml(text):
            if not isinstance(doc, dict):
                continue
            for entity in _as_list(doc.get("entities")):
                if isinstance(entity, dict) and "name" in entity:
                    entities[str(entity["name"]).lower()] = entity

    assert "customer" in entities, "customer not declared; entities: " + repr(sorted(entities))
    assert "orders" in entities, "orders not declared; entities: " + repr(sorted(entities))

    orders = entities["orders"]
    found = False

    for column in _as_list(orders.get("columns")):
        if not isinstance(column, dict):
            continue
        if str(column.get("name", "")).lower() == "customer_id" and _is_ref_customer(column.get("references")):
            found = True

    for fk in _as_list(orders.get("foreign_keys")):
        if not isinstance(fk, dict):
            continue
        columns = [str(c).lower() for c in _as_list(fk.get("columns"))]
        if columns == ["customer_id"] and _is_ref_customer(fk.get("references")):
            found = True

    assert found, (
        "orders declares no foreign key on customer_id referencing ref('customer'): "
        + repr(orders)
    )