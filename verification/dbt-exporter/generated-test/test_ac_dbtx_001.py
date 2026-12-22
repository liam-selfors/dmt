# hotdocs-criterion: sha256:a144a7f6b3fd55cadb36f91b749918cca7914b9ac5c4e0dd66d2b9a5bca5bf45
import importlib.util
import os
import sys
from pathlib import Path

import dbt_exporter


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _gen_dir():
    return next(p for p in Path(dbt_exporter.__file__).resolve().parents if p.name == "gen")


def _dependency(slug):
    module_name = slug.replace("-", "_")
    base = _gen_dir() / slug
    flat = base / (module_name + ".py")
    path = flat if flat.is_file() else base / module_name / "__init__.py"
    existing = sys.modules.get(module_name)
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file and os.path.realpath(existing_file) == os.path.realpath(str(path)):
            return existing
    return load_module(str(path), module_name)


# ---------------------------------------------------------------------------
# Minimal YAML subset reader (block mappings/sequences, flow collections,
# quoted and plain scalars). No third-party packages are used.
# ---------------------------------------------------------------------------

def _strip_comment(line):
    quote = None
    i = 0
    while i < len(line):
        ch = line[i]
        if quote == '"':
            if ch == "\\":
                i += 2
                continue
            if ch == '"':
                quote = None
        elif quote == "'":
            if ch == "'":
                if i + 1 < len(line) and line[i + 1] == "'":
                    i += 2
                    continue
                quote = None
        else:
            if ch in "\"'":
                quote = ch
            elif ch == "#" and (i == 0 or line[i - 1] in " \t"):
                return line[:i].rstrip()
        i += 1
    return line.rstrip()


def _depth(text):
    depth = 0
    quote = None
    i = 0
    while i < len(text):
        ch = text[i]
        if quote == '"':
            if ch == "\\":
                i += 2
                continue
            if ch == '"':
                quote = None
        elif quote == "'":
            if ch == "'":
                if i + 1 < len(text) and text[i + 1] == "'":
                    i += 2
                    continue
                quote = None
        else:
            if ch in "\"'":
                quote = ch
            elif ch in "[{":
                depth += 1
            elif ch in "]}":
                depth -= 1
        i += 1
    return depth


def _colon(text):
    depth = 0
    quote = None
    i = 0
    while i < len(text):
        ch = text[i]
        if quote == '"':
            if ch == "\\":
                i += 2
                continue
            if ch == '"':
                quote = None
        elif quote == "'":
            if ch == "'":
                if i + 1 < len(text) and text[i + 1] == "'":
                    i += 2
                    continue
                quote = None
        else:
            if ch in "\"'":
                quote = ch
            elif ch in "[{":
                depth += 1
            elif ch in "]}":
                depth -= 1
            elif ch == ":" and depth == 0 and (i + 1 == len(text) or text[i + 1] in " \t"):
                return i
        i += 1
    return None


def _resolve(text):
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
        if any(c.isdigit() for c in t):
            return float(t)
    except ValueError:
        pass
    return t


class _Flow:
    def __init__(self, s):
        self.s = s
        self.i = 0

    def ws(self):
        while self.i < len(self.s) and self.s[self.i] in " \t":
            self.i += 1

    def peek(self):
        if self.i >= len(self.s):
            raise ValueError("unexpected end of flow text: " + repr(self.s))
        return self.s[self.i]

    def value(self, key=False):
        self.ws()
        c = self.peek()
        if c == "[":
            return self.seq()
        if c == "{":
            return self.map()
        if c in "\"'":
            return self.quoted()
        return self.plain(key)

    def seq(self):
        self.i += 1
        out = []
        while True:
            self.ws()
            if self.peek() == "]":
                self.i += 1
                return out
            out.append(self.value())
            self.ws()
            if self.peek() == ",":
                self.i += 1
            elif self.peek() != "]":
                raise ValueError("bad flow sequence: " + repr(self.s))

    def map(self):
        self.i += 1
        out = {}
        while True:
            self.ws()
            if self.peek() == "}":
                self.i += 1
                return out
            k = self.value(key=True)
            self.ws()
            if self.peek() == ":":
                self.i += 1
                self.ws()
                if self.peek() in ",}":
                    v = None
                else:
                    v = self.value()
            else:
                v = None
            out[k] = v
            self.ws()
            if self.peek() == ",":
                self.i += 1
            elif self.peek() != "}":
                raise ValueError("bad flow mapping: " + repr(self.s))

    def quoted(self):
        q = self.s[self.i]
        self.i += 1
        out = []
        while True:
            ch = self.peek()
            if q == '"':
                if ch == "\\":
                    nxt = self.s[self.i + 1]
                    out.append({"n": "\n", "t": "\t", '"': '"', "\\": "\\", "/": "/", "0": "\0"}.get(nxt, nxt))
                    self.i += 2
                    continue
                if ch == '"':
                    self.i += 1
                    return "".join(out)
            else:
                if ch == "'":
                    if self.i + 1 < len(self.s) and self.s[self.i + 1] == "'":
                        out.append("'")
                        self.i += 2
                        continue
                    self.i += 1
                    return "".join(out)
            out.append(ch)
            self.i += 1

    def plain(self, key):
        start = self.i
        while self.i < len(self.s):
            ch = self.s[self.i]
            if ch in ",]}":
                break
            if key and ch == ":" and (self.i + 1 == len(self.s) or self.s[self.i + 1] in " ,]}"):
                break
            self.i += 1
        return _resolve(self.s[start:self.i])


def _inline(text):
    t = text.strip()
    if t and t[0] in "[{\"'":
        return _Flow(t).value()
    return _resolve(t)


def _key(text):
    t = text.strip()
    if t and t[0] in "\"'":
        return _Flow(t).value()
    return t


def _is_seq(content):
    return content == "-" or content.startswith("- ")


def _block(lines, idx, indent):
    if _is_seq(lines[idx][1]):
        return _bseq(lines, idx, indent)
    return _bmap(lines, idx, indent)


def _bseq(lines, idx, indent):
    out = []
    while idx < len(lines) and lines[idx][0] == indent and _is_seq(lines[idx][1]):
        content = lines[idx][1]
        rest = content[1:].lstrip()
        if not rest:
            idx += 1
            if idx < len(lines) and lines[idx][0] > indent:
                v, idx = _block(lines, idx, lines[idx][0])
            else:
                v = None
            out.append(v)
        elif _is_seq(rest) or (rest[0] not in "[{" and _colon(rest) is not None):
            new_indent = indent + (len(content) - len(rest))
            lines[idx] = (new_indent, rest)
            v, idx = _block(lines, idx, new_indent)
            out.append(v)
        else:
            out.append(_inline(rest))
            idx += 1
    return out, idx


def _bmap(lines, idx, indent):
    out = {}
    while idx < len(lines) and lines[idx][0] == indent and not _is_seq(lines[idx][1]):
        content = lines[idx][1]
        ci = _colon(content)
        if ci is None:
            raise ValueError("expected a mapping entry: " + repr(content))
        key = _key(content[:ci])
        rest = content[ci + 1:].strip()
        idx += 1
        if rest:
            out[key] = _inline(rest)
        elif idx < len(lines) and (
            lines[idx][0] > indent or (lines[idx][0] == indent and _is_seq(lines[idx][1]))
        ):
            out[key], idx = _block(lines, idx, lines[idx][0])
        else:
            out[key] = None
    return out, idx


def parse_yaml(text):
    lines = []
    buf = None
    for raw in text.split("\n"):
        stripped = _strip_comment(raw)
        if buf is not None:
            buf = (buf[0], buf[1] + " " + stripped.strip())
            if _depth(buf[1]) <= 0:
                lines.append(buf)
                buf = None
            continue
        content = stripped.strip()
        if not content or content in ("---", "..."):
            continue
        indent = len(stripped) - len(stripped.lstrip(" "))
        if _depth(content) > 0:
            buf = (indent, content)
            continue
        lines.append((indent, content))
    if buf is not None:
        lines.append(buf)
    if not lines:
        return None
    value, idx = _block(lines, 0, lines[0][0])
    assert idx == len(lines), "unparsed YAML remains at line " + repr(lines[idx])
    return value


# ---------------------------------------------------------------------------


def _build_manifest(mt):
    customer = mt.Node(
        unique_id="entity.shop.customer",
        resource_type="entity",
        package="shop",
        name="customer",
        database=None,
        schema="core",
        description="Customers",
        tags=["crm"],
        columns=[
            mt.Column(name="id", type="bigint", nullable=False),
            mt.Column(name="email", type="string(320)", nullable=False, classification="pii"),
        ],
        primary_key=mt.KeyConstraint(name="pk_customer", columns=["id"]),
        unique_keys=[mt.KeyConstraint(name="uq_customer_email", columns=["email"])],
        original_file_path="models/customer.yml",
    )
    orders = mt.Node(
        unique_id="entity.shop.orders",
        resource_type="entity",
        package="shop",
        name="orders",
        database=None,
        schema="core",
        columns=[
            mt.Column(name="id", type="bigint", nullable=False),
            mt.Column(name="customer_id", type="bigint", nullable=False),
            mt.Column(name="status", type="string", accepted_values=["new", "paid"]),
        ],
        primary_key=mt.KeyConstraint(name="pk_orders", columns=["id"]),
        foreign_keys=[
            mt.ForeignKey(
                name="fk_orders_customer",
                columns=["customer_id"],
                ref_unique_id="entity.shop.customer",
                referenced_columns=["id"],
            )
        ],
        original_file_path="models/orders.yml",
    )
    return mt.Manifest(
        metadata=mt.new_metadata(),
        project_name="shop",
        target_name="dev",
        adapter_type="duckdb",
        defaults={"enforcement": "auto", "strict_constraints": False},
        nodes={"entity.shop.customer": customer, "entity.shop.orders": orders},
    )


def test_ac_dbtx_001_sources_file_for_schema():
    mt = _dependency("manifest-types")
    dc = _dependency("dialect-core")
    manifest = _build_manifest(mt)
    dialect = dc.BaseDialect()

    files = dbt_exporter.export(manifest, dialect)

    assert "sources/core.yml" in files, sorted(files)
    doc = parse_yaml(files["sources/core.yml"])
    assert isinstance(doc, dict)

    sources = doc["sources"]
    core = [s for s in sources if s.get("name") == "core"]
    assert len(core) == 1, sources
    source = core[0]

    tables = {t["name"]: t for t in source["tables"]}
    assert "customer" in tables, source["tables"]
    customer = tables["customer"]

    assert customer["description"] == "Customers"
    assert customer["tags"] == ["crm"]
    assert customer["meta"]["dmt"]["unique_id"] == "entity.shop.customer"

    columns = {c["name"]: c for c in customer["columns"]}
    assert columns["id"]["data_type"] == "BIGINT"
    assert columns["id"]["data_tests"] == ["not_null", "unique"]
    assert columns["email"]["meta"]["dmt"]["classification"] == "pii"