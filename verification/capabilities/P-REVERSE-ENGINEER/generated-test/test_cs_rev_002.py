# hotdocs-criterion: sha256:488e6dde3aa242cc964b4ce6364f81e704caf39f0b37da426341d0edd1087a2e
"""CS-REV-002: `dmt import ddl --dialect postgres <file> --out models/imported`
writes model files that declare both entities, and orders declares a foreign
key on customer_id that references ref('customer'), either inline on the
column or as an entry of its foreign_keys list."""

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
# Minimal YAML reader (no third-party packages): block mappings, block
# sequences, flow collections, quoted and plain scalars, block scalars.
# ---------------------------------------------------------------------------

_QUOTE_START = " \t[{,:-"


def _strip_comment(s):
    q = None
    idx = 0
    while idx < len(s):
        ch = s[idx]
        if q:
            if q == '"' and ch == "\\":
                idx += 2
                continue
            if ch == q:
                q = None
        else:
            if ch in "'\"" and (idx == 0 or s[idx - 1] in _QUOTE_START):
                q = ch
            elif ch == "#" and (idx == 0 or s[idx - 1] in " \t"):
                return s[:idx].rstrip()
        idx += 1
    return s.rstrip()


def _split_key(s):
    depth = 0
    q = None
    idx = 0
    while idx < len(s):
        ch = s[idx]
        if q:
            if q == '"' and ch == "\\":
                idx += 2
                continue
            if ch == q:
                q = None
        else:
            if ch in "'\"" and (idx == 0 or s[idx - 1] in _QUOTE_START):
                q = ch
            elif ch in "[{":
                depth += 1
            elif ch in "]}":
                depth -= 1
            elif ch == ":" and depth == 0 and (idx + 1 == len(s) or s[idx + 1] in " \t"):
                return s[:idx].strip(), s[idx + 1:].strip()
        idx += 1
    return None


def _plain(s):
    s = s.strip()
    if s in ("", "~", "null", "Null", "NULL"):
        return None
    if s in ("true", "True", "TRUE"):
        return True
    if s in ("false", "False", "FALSE"):
        return False
    if re.fullmatch(r"[-+]?\d+", s):
        return int(s)
    return s


class _Flow:
    def __init__(self, s):
        self.s = s
        self.pos = 0

    def ws(self):
        while self.pos < len(self.s) and self.s[self.pos] in " \t":
            self.pos += 1

    def value(self):
        self.ws()
        if self.pos >= len(self.s):
            return None
        ch = self.s[self.pos]
        if ch == "[":
            return self.seq()
        if ch == "{":
            return self.mapping()
        if ch == '"':
            start = self.pos
            self.pos += 1
            while self.pos < len(self.s):
                c = self.s[self.pos]
                if c == "\\":
                    self.pos += 2
                    continue
                if c == '"':
                    break
                self.pos += 1
            self.pos += 1
            raw = self.s[start:self.pos]
            try:
                return json.loads(raw)
            except ValueError:
                return raw[1:-1]
        if ch == "'":
            self.pos += 1
            out = []
            while self.pos < len(self.s):
                c = self.s[self.pos]
                if c == "'":
                    if self.pos + 1 < len(self.s) and self.s[self.pos + 1] == "'":
                        out.append("'")
                        self.pos += 2
                        continue
                    self.pos += 1
                    break
                out.append(c)
                self.pos += 1
            return "".join(out)
        start = self.pos
        while self.pos < len(self.s):
            c = self.s[self.pos]
            if c in ",]}":
                break
            if c == ":" and (self.pos + 1 == len(self.s) or self.s[self.pos + 1] in " \t,]}"):
                break
            self.pos += 1
        return _plain(self.s[start:self.pos])

    def seq(self):
        self.pos += 1
        out = []
        while True:
            self.ws()
            if self.pos >= len(self.s):
                raise ValueError("unterminated flow sequence")
            if self.s[self.pos] == "]":
                self.pos += 1
                return out
            out.append(self.value())
            self.ws()
            if self.pos < len(self.s) and self.s[self.pos] == ",":
                self.pos += 1

    def mapping(self):
        self.pos += 1
        out = {}
        while True:
            self.ws()
            if self.pos >= len(self.s):
                raise ValueError("unterminated flow mapping")
            if self.s[self.pos] == "}":
                self.pos += 1
                return out
            k = self.value()
            self.ws()
            v = None
            if self.pos < len(self.s) and self.s[self.pos] == ":":
                self.pos += 1
                v = self.value()
            out[k] = v
            self.ws()
            if self.pos < len(self.s) and self.s[self.pos] == ",":
                self.pos += 1


def _scalar(s):
    s = s.strip()
    if s.startswith("!!"):
        parts = s.split(None, 1)
        s = parts[1] if len(parts) > 1 else ""
    if not s:
        return None
    if s[0] in "[{'\"":
        return _Flow(s).value()
    return _plain(s)


def _is_item(c):
    return c == "-" or c.startswith("- ")


def parse_yaml(text):
    lines = []
    for raw in text.splitlines():
        stripped = raw.strip()
        if not stripped or stripped.startswith("#"):
            continue
        if stripped in ("---", "...") or stripped.startswith("%"):
            continue
        indent = len(raw) - len(raw.lstrip(" "))
        lines.append([indent, _strip_comment(raw.strip()), raw])
    n = len(lines)

    def node(i, indent):
        c = lines[i][1]
        if _is_item(c):
            return seq(i, indent)
        if _split_key(c) is not None:
            return mapping(i, indent)
        return _scalar(c), i + 1

    def seq(i, indent):
        out = []
        while i < n and lines[i][0] == indent and _is_item(lines[i][1]):
            c = lines[i][1]
            rest = c[1:].lstrip()
            if not rest:
                i += 1
                if i < n and lines[i][0] > indent:
                    v, i = node(i, lines[i][0])
                else:
                    v = None
            else:
                new_indent = indent + (len(c) - len(rest))
                lines[i][0] = new_indent
                lines[i][1] = rest
                v, i = node(i, new_indent)
            out.append(v)
        return out, i

    def mapping(i, indent):
        out = {}
        while i < n and lines[i][0] == indent and not _is_item(lines[i][1]):
            kv = _split_key(lines[i][1])
            if kv is None:
                raise ValueError("not a mapping entry: " + repr(lines[i][1]))
            k = _scalar(kv[0])
            v = kv[1]
            i += 1
            if v == "" or v.startswith("&"):
                if i < n and (lines[i][0] > indent or (lines[i][0] == indent and _is_item(lines[i][1]))):
                    val, i = node(i, lines[i][0])
                else:
                    val = None
            elif v[0] in "|>":
                block = []
                while i < n and lines[i][0] > indent:
                    block.append(lines[i][2])
                    i += 1
                if block:
                    m = min(len(b) - len(b.lstrip(" ")) for b in block)
                    val = "\n".join(b[m:] for b in block)
                    if "-" not in v:
                        val += "\n"
                else:
                    val = ""
            else:
                val = _scalar(v)
            out[k] = val
        return out, i

    if n == 0:
        return None
    value, i = node(0, lines[0][0])
    if i != n:
        raise ValueError("unparsed content at line " + repr(lines[i][2]))
    return value


# ---------------------------------------------------------------------------


def _norm_ref(value):
    if not isinstance(value, str):
        return value
    return re.sub(r"\s+", "", value).replace('"', "'")


def _as_list(value):
    if value is None:
        return []
    if isinstance(value, list):
        return value
    return [value]


def _write_project(project):
    project.mkdir(parents=True)
    (project / "dmt_project.yml").write_text("name: shop\nconfig-version: 1\n")
    (project / "profiles.yml").write_text(
        "shop:\n"
        "  target: dev\n"
        "  outputs:\n"
        "    dev:\n"
        "      type: duckdb\n"
        "      path: " + json.dumps(str(project / "dev.duckdb")) + "\n"
        "      schema: main\n"
    )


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
    "    CONSTRAINT orders_customer_fk FOREIGN KEY (customer_id) REFERENCES customer (id)\n"
    ");\n"
)


def _fk_declared_structured(orders):
    for col in _as_list(orders.get("columns")):
        if isinstance(col, dict) and col.get("name") == "customer_id":
            if _norm_ref(col.get("references")) == "ref('customer')":
                return True
    for fk in _as_list(orders.get("foreign_keys")):
        if not isinstance(fk, dict):
            continue
        cols = _as_list(fk.get("columns"))
        if cols == ["customer_id"] and _norm_ref(fk.get("references")) == "ref('customer')":
            return True
    return False


def test_cs_rev_002_import_ddl_declares_entities_and_foreign_key(tmp_path, capsys):
    project = tmp_path / "project"
    _write_project(project)
    ddl_dir = tmp_path / "ddl"
    ddl_dir.mkdir()
    ddl_file = ddl_dir / "shop.sql"
    ddl_file.write_text(DDL)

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
    assert rc == 0, "import ddl exited " + repr(rc) + ": " + output

    out_dir = project / "models" / "imported"
    assert out_dir.is_dir(), "no output directory written: " + output
    files = sorted(
        p for p in out_dir.rglob("*") if p.is_file() and p.suffix in (".yml", ".yaml")
    )
    assert files, "no model files written under models/imported"

    texts = {p: p.read_text() for p in files}

    entities = {}
    parse_ok = True
    for p, text in texts.items():
        try:
            doc = parse_yaml(text)
        except Exception:
            parse_ok = False
            break
        if not isinstance(doc, dict):
            continue
        for ent in _as_list(doc.get("entities")):
            if isinstance(ent, dict) and isinstance(ent.get("name"), str):
                entities[ent["name"]] = ent

    if parse_ok:
        assert "customer" in entities, "customer not declared; entities: " + repr(sorted(entities))
        assert "orders" in entities, "orders not declared; entities: " + repr(sorted(entities))
        assert _fk_declared_structured(entities["orders"]), (
            "orders declares no foreign key on customer_id referencing ref('customer'): "
            + repr(entities["orders"])
        )
    else:
        # Fallback textual check for YAML constructs the minimal reader does not cover.
        all_text = "\n".join(texts.values())
        for name in ("customer", "orders"):
            pattern = r"(?m)\bname:\s*['\"]?" + re.escape(name) + r"['\"]?\s*$"
            assert re.search(pattern, all_text), name + " not declared in written model files"
        orders_texts = [
            t for t in texts.values()
            if re.search(r"(?m)\bname:\s*['\"]?orders['\"]?\s*$", t)
        ]
        assert orders_texts
        normalized = "\n".join(orders_texts).replace("''", "'").replace('"', "'")
        normalized = re.sub(r"ref\(\s*'customer'\s*\)", "ref('customer')", normalized)
        assert "customer_id" in normalized
        assert "ref('customer')" in normalized