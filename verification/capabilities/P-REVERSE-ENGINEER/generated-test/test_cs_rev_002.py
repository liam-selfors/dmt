# hotdocs-criterion: sha256:3aac3f79b01cf89e63f49d3fb5c4f662cd8a3328e1f53cd733ecfb2ec941a52f
"""CS-REV-002: `dmt import ddl --dialect postgres <file> --out models/imported`
writes model files that declare customer and orders, where orders declares a
foreign key on customer_id referencing ref('customer'), either inline on the
column or as an entry of the entity's foreign_keys list."""

import re
from pathlib import Path

import catalog_introspector  # noqa: F401
import connectors  # noqa: F401
import ddl_importer  # noqa: F401
import diff_engine  # noqa: F401
import interop_task
import reverse_engineer  # noqa: F401


# --------------------------------------------------------------------------
# Minimal YAML-subset reader (no third-party packages allowed).
# Handles block mappings/sequences, flow collections, quoted/plain scalars,
# block scalars and multi-line continuations.
# --------------------------------------------------------------------------

_OPENERS = " \t[{,:"


def _scan(s, stop):
    """Walk s tracking quotes and flow depth; call stop(i, depth) outside quotes."""
    quote = None
    depth = 0
    i = 0
    n = len(s)
    while i < n:
        ch = s[i]
        if quote is not None:
            if quote == "'" and ch == "'":
                if i + 1 < n and s[i + 1] == "'":
                    i += 2
                    continue
                quote = None
            elif quote == '"' and ch == "\\":
                i += 2
                continue
            elif quote == '"' and ch == '"':
                quote = None
            i += 1
            continue
        if ch in "'\"" and (i == 0 or s[i - 1] in _OPENERS):
            quote = ch
            i += 1
            continue
        if ch in "[{":
            depth += 1
        elif ch in "]}":
            depth -= 1
        r = stop(i, depth)
        if r is not None:
            return r
        i += 1
    return None


def _find_colon(s):
    def stop(i, depth):
        if s[i] == ":" and depth == 0 and (i + 1 == len(s) or s[i + 1] in " \t"):
            return i
        return None

    return _scan(s, stop)


def _strip_comment(s):
    def stop(i, depth):
        if s[i] == "#" and (i == 0 or s[i - 1] in " \t"):
            return i
        return None

    cut = _scan(s, stop)
    return s if cut is None else s[:cut].rstrip()


def _balanced(s):
    state = {"depth": 0, "quote_open": False}
    quote = None
    depth = 0
    i = 0
    n = len(s)
    while i < n:
        ch = s[i]
        if quote is not None:
            if quote == "'" and ch == "'":
                if i + 1 < n and s[i + 1] == "'":
                    i += 2
                    continue
                quote = None
            elif quote == '"' and ch == "\\":
                i += 2
                continue
            elif quote == '"' and ch == '"':
                quote = None
            i += 1
            continue
        if ch in "'\"" and (i == 0 or s[i - 1] in _OPENERS):
            quote = ch
        elif ch in "[{":
            depth += 1
        elif ch in "]}":
            depth -= 1
        i += 1
    state["depth"] = depth
    state["quote_open"] = quote is not None
    return depth <= 0 and not state["quote_open"]


def _unquote_double(body):
    out = []
    i = 0
    escapes = {"n": "\n", "t": "\t", "r": "\r", "\\": "\\", '"': '"', "/": "/", "0": "\0", " ": " "}
    while i < len(body):
        ch = body[i]
        if ch == "\\" and i + 1 < len(body):
            nxt = body[i + 1]
            if nxt == "u" and i + 5 < len(body) + 0:
                try:
                    out.append(chr(int(body[i + 2:i + 6], 16)))
                    i += 6
                    continue
                except ValueError:
                    pass
            out.append(escapes.get(nxt, nxt))
            i += 2
            continue
        out.append(ch)
        i += 1
    return "".join(out)


def _plain(text):
    t = text.strip()
    if t in ("", "~", "null", "Null", "NULL"):
        return None
    if t in ("true", "True", "TRUE"):
        return True
    if t in ("false", "False", "FALSE"):
        return False
    if re.fullmatch(r"[-+]?\d+", t):
        return int(t)
    return t


def _scalar(text):
    t = text.strip()
    if len(t) >= 2 and t[0] == "'" and t[-1] == "'":
        return t[1:-1].replace("''", "'")
    if len(t) >= 2 and t[0] == '"' and t[-1] == '"':
        return _unquote_double(t[1:-1])
    return _plain(t)


class _Flow:
    def __init__(self, s):
        self.s = s
        self.p = 0

    def ws(self):
        while self.p < len(self.s) and self.s[self.p] in " \t\r\n":
            self.p += 1

    def value(self, key_mode=False):
        self.ws()
        if self.p >= len(self.s):
            return None
        ch = self.s[self.p]
        if ch == "[":
            return self.seq()
        if ch == "{":
            return self.mapping()
        if ch in "'\"":
            return self.quoted(ch)
        return self.plain(key_mode)

    def quoted(self, q):
        start = self.p
        self.p += 1
        while self.p < len(self.s):
            ch = self.s[self.p]
            if q == "'" and ch == "'":
                if self.p + 1 < len(self.s) and self.s[self.p + 1] == "'":
                    self.p += 2
                    continue
                self.p += 1
                break
            if q == '"' and ch == "\\":
                self.p += 2
                continue
            if q == '"' and ch == '"':
                self.p += 1
                break
            self.p += 1
        return _scalar(self.s[start:self.p])

    def plain(self, key_mode):
        start = self.p
        while self.p < len(self.s):
            ch = self.s[self.p]
            if ch in ",]}":
                break
            if key_mode and ch == ":" and (
                self.p + 1 >= len(self.s) or self.s[self.p + 1] in " \t,]}"
            ):
                break
            self.p += 1
        return _plain(self.s[start:self.p])

    def seq(self):
        self.p += 1
        items = []
        while True:
            self.ws()
            if self.p >= len(self.s):
                return items
            if self.s[self.p] == "]":
                self.p += 1
                return items
            items.append(self.value())
            self.ws()
            if self.p < len(self.s) and self.s[self.p] == ",":
                self.p += 1

    def mapping(self):
        self.p += 1
        result = {}
        while True:
            self.ws()
            if self.p >= len(self.s):
                return result
            if self.s[self.p] == "}":
                self.p += 1
                return result
            key = self.value(key_mode=True)
            self.ws()
            val = None
            if self.p < len(self.s) and self.s[self.p] == ":":
                self.p += 1
                self.ws()
                if self.p < len(self.s) and self.s[self.p] not in ",}":
                    val = self.value()
            result[key] = val
            self.ws()
            if self.p < len(self.s) and self.s[self.p] == ",":
                self.p += 1


def _is_seq_item(content):
    return content == "-" or content.startswith("- ")


def _inline_value(lines, i, text, indent):
    if text[0] in "[{" or (text[0] in "'\"" and not _balanced(text)):
        while not _balanced(text) and i + 1 < len(lines) and lines[i + 1][0] > indent:
            i += 1
            text = text + " " + lines[i][1]
        if text[0] in "[{":
            return _Flow(text).value(), i + 1
        return _scalar(text), i + 1
    if text[0] not in "'\"":
        while i + 1 < len(lines) and lines[i + 1][0] > indent and not _is_seq_item(lines[i + 1][1]) \
                and _find_colon(lines[i + 1][1]) is None:
            i += 1
            text = text + " " + lines[i][1]
    return _scalar(text), i + 1


def _block(lines, i, indent):
    content = lines[i][1]
    if _is_seq_item(content):
        return _seq(lines, i, indent)
    if content[0] not in "[{" and _find_colon(content) is not None:
        return _map(lines, i, indent)
    return _inline_value(lines, i, content, indent)


def _seq(lines, i, indent):
    items = []
    while i < len(lines) and lines[i][0] == indent and _is_seq_item(lines[i][1]):
        content = lines[i][1]
        rest = content[1:].lstrip(" ")
        if rest == "":
            i += 1
            if i < len(lines) and lines[i][0] > indent:
                v, i = _block(lines, i, lines[i][0])
            else:
                v = None
        else:
            offset = indent + (len(content) - len(rest))
            lines[i] = [offset, rest]
            v, i = _block(lines, i, offset)
        items.append(v)
    return items, i


def _map(lines, i, indent):
    result = {}
    while i < len(lines) and lines[i][0] == indent and not _is_seq_item(lines[i][1]):
        content = lines[i][1]
        c = _find_colon(content)
        if c is None:
            break
        key = _scalar(content[:c])
        val_text = content[c + 1:].strip()
        if val_text == "":
            i += 1
            if i < len(lines) and (
                lines[i][0] > indent or (lines[i][0] == indent and _is_seq_item(lines[i][1]))
            ):
                v, i = _block(lines, i, lines[i][0])
            else:
                v = None
        elif val_text[0] in "|>":
            i += 1
            parts = []
            while i < len(lines) and lines[i][0] > indent:
                parts.append(lines[i][1])
                i += 1
            v = ("\n" if val_text[0] == "|" else " ").join(parts)
        else:
            v, i = _inline_value(lines, i, val_text, indent)
        result[key] = v
    return result, i


def parse_yaml(text):
    lines = []
    for raw in text.splitlines():
        stripped = raw.strip()
        if not stripped or stripped.startswith("#") or stripped in ("---", "..."):
            continue
        indent = len(raw) - len(raw.lstrip(" "))
        content = _strip_comment(stripped)
        if content:
            lines.append([indent, content])
    if not lines:
        return None
    value, _ = _block(lines, 0, lines[0][0])
    return value


# --------------------------------------------------------------------------
# Test
# --------------------------------------------------------------------------

REF_CUSTOMER = re.compile(r"""^\s*ref\(\s*(['"])customer\1\s*\)\s*$""")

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


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _make_project(project):
    project.mkdir(parents=True)
    (project / "models").mkdir()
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


def _is_ref_customer(value):
    return isinstance(value, str) and REF_CUSTOMER.match(value) is not None


def _columns_are_customer_id(cols):
    if isinstance(cols, str):
        cols = [cols]
    if not isinstance(cols, list):
        return False
    return [str(c) for c in cols] == ["customer_id"]


def _has_fk_to_customer(entity):
    for col in entity.get("columns") or []:
        if isinstance(col, dict) and col.get("name") == "customer_id":
            if _is_ref_customer(col.get("references")):
                return True
    for fk in entity.get("foreign_keys") or []:
        if not isinstance(fk, dict):
            continue
        if _columns_are_customer_id(fk.get("columns")) and _is_ref_customer(fk.get("references")):
            return True
    return False


def test_cs_rev_002_import_ddl_declares_entities_and_foreign_key(tmp_path, capsys):
    project = tmp_path / "project"
    _make_project(project)
    ddl_dir = tmp_path / "ddl"
    ddl_dir.mkdir()
    ddl_file = ddl_dir / "shop.sql"
    ddl_file.write_text(DDL)

    code = interop_task.main(
        [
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
    )
    out = capsys.readouterr()
    assert code == 0, "import ddl exited " + repr(code) + "\nstdout:\n" + out.out + "\nstderr:\n" + out.err

    out_dir = project / "models" / "imported"
    assert out_dir.is_dir(), "no output directory " + str(out_dir)
    files = sorted(
        p for p in out_dir.rglob("*") if p.is_file() and p.suffix in (".yml", ".yaml")
    )
    assert files, "import wrote no model files under " + str(out_dir)

    entities = {}
    texts = []
    for path in files:
        text = path.read_text()
        texts.append(str(path) + ":\n" + text)
        doc = parse_yaml(text)
        assert isinstance(doc, dict), "model file is not a mapping: " + str(path)
        for entity in doc.get("entities") or []:
            if isinstance(entity, dict) and isinstance(entity.get("name"), str):
                entities[entity["name"]] = entity

    dump = "\n".join(texts)
    assert "customer" in entities, "customer entity not declared in:\n" + dump
    assert "orders" in entities, "orders entity not declared in:\n" + dump

    assert _has_fk_to_customer(entities["orders"]), (
        "orders declares no foreign key on customer_id referencing ref('customer'):\n" + dump
    )