# hotdocs-criterion: sha256:cc337bd7489c28a010ddbcae99695dff204581c6d87e0c435e139c95dc993174
"""CS-REV-002: `dmt import ddl --dialect postgres <file> --out models/imported`
writes model files declaring customer and orders, where orders declares a
foreign key on customer_id that references ref('customer'), either inline on
the column or as an entry of its foreign_keys list."""

import json
import os
from pathlib import Path

import catalog_introspector  # noqa: F401
import connectors  # noqa: F401
import ddl_importer  # noqa: F401
import diff_engine  # noqa: F401
import interop_task
import reverse_engineer  # noqa: F401


DDL_TEXT = (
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


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


# ---------------------------------------------------------------------------
# Minimal YAML reader (no third-party packages): block mappings and
# sequences, flow collections, quoted and plain scalars, block scalars.
# ---------------------------------------------------------------------------

class _YamlError(Exception):
    pass


def _strip_comment(text):
    quote = None
    i = 0
    while i < len(text):
        ch = text[i]
        if quote:
            if quote == "'" and ch == "'":
                if i + 1 < len(text) and text[i + 1] == "'":
                    i += 2
                    continue
                quote = None
            elif quote == '"' and ch == "\\":
                i += 2
                continue
            elif quote == '"' and ch == '"':
                quote = None
        else:
            if ch in ("'", '"') and (i == 0 or text[i - 1] in " [{,:-"):
                quote = ch
            elif ch == "#" and (i == 0 or text[i - 1] in " \t"):
                return text[:i].rstrip()
        i += 1
    return text.rstrip()


def _find_key_colon(text):
    quote = None
    depth = 0
    i = 0
    while i < len(text):
        ch = text[i]
        if quote:
            if quote == "'" and ch == "'":
                if i + 1 < len(text) and text[i + 1] == "'":
                    i += 2
                    continue
                quote = None
            elif quote == '"' and ch == "\\":
                i += 2
                continue
            elif quote == '"' and ch == '"':
                quote = None
        else:
            if ch in ("'", '"') and i == 0:
                quote = ch
            elif ch in "[{":
                depth += 1
            elif ch in "]}":
                depth -= 1
            elif ch == ":" and depth == 0 and (i + 1 == len(text) or text[i + 1] in " \t"):
                return i
        i += 1
    return -1


def _plain(text):
    t = text.strip()
    if t in ("", "~", "null", "Null", "NULL"):
        return None
    if t in ("true", "True", "TRUE"):
        return True
    if t in ("false", "False", "FALSE"):
        return False
    try:
        return int(t)
    except ValueError:
        pass
    try:
        return float(t)
    except ValueError:
        pass
    return t


class _Flow:
    def __init__(self, text):
        self.s = text
        self.i = 0

    def ws(self):
        while self.i < len(self.s) and self.s[self.i] in " \t":
            self.i += 1

    def value(self, stops):
        self.ws()
        if self.i >= len(self.s):
            return None
        ch = self.s[self.i]
        if ch == "[":
            return self.seq()
        if ch == "{":
            return self.map()
        if ch == "'":
            return self.single()
        if ch == '"':
            return self.double()
        start = self.i
        while self.i < len(self.s) and self.s[self.i] not in stops:
            if self.s[self.i] == ":" and ":" in stops and (
                self.i + 1 == len(self.s) or self.s[self.i + 1] in " \t,]}"
            ):
                break
            self.i += 1
        return _plain(self.s[start:self.i])

    def single(self):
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
        raise _YamlError("unterminated single-quoted scalar")

    def double(self):
        start = self.i
        self.i += 1
        while self.i < len(self.s):
            ch = self.s[self.i]
            if ch == "\\":
                self.i += 2
                continue
            if ch == '"':
                self.i += 1
                return json.loads(self.s[start:self.i])
            self.i += 1
        raise _YamlError("unterminated double-quoted scalar")

    def seq(self):
        self.i += 1
        out = []
        while True:
            self.ws()
            if self.i >= len(self.s):
                raise _YamlError("unterminated flow sequence")
            if self.s[self.i] == "]":
                self.i += 1
                return out
            out.append(self.value(",]"))
            self.ws()
            if self.i < len(self.s) and self.s[self.i] == ",":
                self.i += 1

    def map(self):
        self.i += 1
        out = {}
        while True:
            self.ws()
            if self.i >= len(self.s):
                raise _YamlError("unterminated flow mapping")
            if self.s[self.i] == "}":
                self.i += 1
                return out
            key = self.value(":,}")
            self.ws()
            val = None
            if self.i < len(self.s) and self.s[self.i] == ":":
                self.i += 1
                val = self.value(",}")
            out[key] = val
            self.ws()
            if self.i < len(self.s) and self.s[self.i] == ",":
                self.i += 1


def _scalar(text):
    t = text.strip()
    if not t:
        return None
    if t[0] in "[{'\"":
        parser = _Flow(t)
        val = parser.value("")
        parser.ws()
        if parser.i != len(t):
            raise _YamlError("trailing text after flow value: " + repr(t))
        return val
    return _plain(t)


def _key(text):
    t = text.strip()
    if t and t[0] in "'\"":
        return _scalar(t)
    return t


def _parse_yaml(text):
    lines = []
    raw_lines = text.splitlines()
    for raw in raw_lines:
        if raw.strip() in ("---", "..."):
            continue
        stripped = _strip_comment(raw)
        if not stripped.strip():
            lines.append(None)
            continue
        indent = len(stripped) - len(stripped.lstrip(" "))
        lines.append([indent, stripped.strip(), raw])
    items = [ln for ln in lines if ln is not None]
    # Keep raw lines for block scalars by index into items.
    if not items:
        return None
    value, idx = _parse_block(items, 0, items[0][0])
    if idx != len(items):
        raise _YamlError("unparsed content at: " + repr(items[idx][1]))
    return value


def _is_seq_item(content):
    return content == "-" or content.startswith("- ")


def _parse_block(items, i, indent):
    if _is_seq_item(items[i][1]):
        return _parse_seq(items, i, indent)
    return _parse_map(items, i, indent)


def _parse_seq(items, i, indent):
    out = []
    while i < len(items) and items[i][0] == indent and _is_seq_item(items[i][1]):
        content = items[i][1]
        rest = content[1:].strip()
        if not rest:
            if i + 1 < len(items) and items[i + 1][0] > indent:
                val, i = _parse_block(items, i + 1, items[i + 1][0])
            else:
                val, i = None, i + 1
            out.append(val)
            continue
        if rest[0] not in "[{'\"" and _find_key_colon(rest) > 0 or (
            rest[0] in "'\"" and _find_key_colon(rest) > 0
        ):
            new_indent = indent + (len(content) - len(content[1:].lstrip())) 
            items[i] = [new_indent, rest, items[i][2]]
            val, i = _parse_map(items, i, new_indent)
            out.append(val)
            continue
        if _is_seq_item(rest):
            new_indent = indent + (len(content) - len(content[1:].lstrip()))
            items[i] = [new_indent, rest, items[i][2]]
            val, i = _parse_seq(items, i, new_indent)
            out.append(val)
            continue
        out.append(_scalar(rest))
        i += 1
    return out, i


def _parse_map(items, i, indent):
    out = {}
    while i < len(items) and items[i][0] == indent and not _is_seq_item(items[i][1]):
        content = items[i][1]
        pos = _find_key_colon(content)
        if pos < 0:
            raise _YamlError("expected a mapping key: " + repr(content))
        key = _key(content[:pos])
        rest = content[pos + 1:].strip()
        i += 1
        if not rest:
            if i < len(items) and (
                items[i][0] > indent
                or (items[i][0] == indent and _is_seq_item(items[i][1]))
            ):
                val, i = _parse_block(items, i, items[i][0])
            else:
                val = None
        elif rest[0] in "|>":
            parts = []
            while i < len(items) and items[i][0] > indent:
                parts.append(items[i][1])
                i += 1
            val = "\n".join(parts)
        else:
            val = _scalar(rest)
        out[key] = val
    return out, i


# ---------------------------------------------------------------------------


def _norm_ref(value):
    return "".join(str(value).split()).replace('"', "'")


def _as_list(value):
    if value is None:
        return []
    if isinstance(value, list):
        return value
    return [value]


def _write_project(project):
    (project / "dmt_project.yml").write_text("name: shop\nconfig-version: 1\n")
    profiles = (
        "shop:\n"
        "  target: dev\n"
        "  outputs:\n"
        "    dev:\n"
        "      type: duckdb\n"
        "      path: " + json.dumps(str(project / "dev.duckdb")) + "\n"
        "      schema: main\n"
    )
    (project / "profiles.yml").write_text(profiles)


def test_cs_rev_002_import_ddl_declares_entities_and_foreign_key(tmp_path, capsys):
    project = tmp_path / "project"
    project.mkdir()
    _write_project(project)
    ddl_file = project / "schema.sql"
    ddl_file.write_text(DDL_TEXT)

    rc = interop_task.main(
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
    captured = capsys.readouterr()
    output = captured.out + captured.err
    assert rc == 0, "dmt import ddl failed with " + repr(rc) + ":\n" + output

    out_dir = project / "models" / "imported"
    assert out_dir.is_dir(), "no output directory written:\n" + output
    files = sorted(
        p for p in out_dir.rglob("*") if p.is_file() and p.suffix in (".yml", ".yaml")
    )
    assert files, "no model files written under models/imported:\n" + output

    entities = {}
    texts = {}
    for path in files:
        text = path.read_text()
        texts[str(path)] = text
        try:
            data = _parse_yaml(text)
        except _YamlError as exc:
            raise AssertionError(
                "could not read model file " + str(path) + ": " + str(exc) + "\n" + text
            )
        if not isinstance(data, dict):
            continue
        for entity in _as_list(data.get("entities")):
            if isinstance(entity, dict) and "name" in entity:
                entities[str(entity["name"])] = entity

    all_text = "\n".join(k + ":\n" + v for k, v in texts.items())
    assert "customer" in entities, "entity customer not declared:\n" + all_text
    assert "orders" in entities, "entity orders not declared:\n" + all_text

    orders = entities["orders"]
    target = "ref('customer')"

    inline = False
    for column in _as_list(orders.get("columns")):
        if not isinstance(column, dict):
            continue
        if str(column.get("name")) == "customer_id" and column.get("references") is not None:
            if _norm_ref(column.get("references")) == target:
                inline = True

    listed = False
    for fk in _as_list(orders.get("foreign_keys")):
        if not isinstance(fk, dict):
            continue
        cols = [str(c) for c in _as_list(fk.get("columns"))]
        if cols == ["customer_id"] and fk.get("references") is not None:
            if _norm_ref(fk.get("references")) == target:
                listed = True

    assert inline or listed, (
        "orders does not declare a foreign key on customer_id referencing "
        "ref('customer'):\n" + all_text
    )