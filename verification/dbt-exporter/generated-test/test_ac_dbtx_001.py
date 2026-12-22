# hotdocs-criterion: sha256:245368b16c99a0860763d06deb9ff4d37854b9f88c96c01895e2eab2160084c8
"""AC-DBTX-001: export writes sources/<schema>.yml shaped per DbtFiles.md.

Covers: R-DBTX-001
"""

import importlib.util
import re
import sys
from pathlib import Path

import dbt_exporter


# ---------------------------------------------------------------------------
# helpers
# ---------------------------------------------------------------------------

def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _gen_dir():
    return next(
        p for p in Path(dbt_exporter.__file__).resolve().parents if p.name == "gen"
    )


def _load_dep(slug):
    module_name = slug.replace("-", "_")
    base = _gen_dir() / slug
    flat = base / (module_name + ".py")
    path = flat if flat.is_file() else base / module_name / "__init__.py"
    existing = sys.modules.get(module_name)
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file and Path(existing_file).resolve() == path.resolve():
            return existing
    return load_module(str(path), module_name)


# ---------------------------------------------------------------------------
# minimal YAML reader (block + flow subset), no third-party packages
# ---------------------------------------------------------------------------

def _strip_comment(line):
    in_s = False
    in_d = False
    i = 0
    while i < len(line):
        c = line[i]
        if in_d:
            if c == "\\":
                i += 2
                continue
            if c == '"':
                in_d = False
        elif in_s:
            if c == "'":
                in_s = False
        else:
            if c == '"':
                in_d = True
            elif c == "'":
                in_s = True
            elif c == "#" and (i == 0 or line[i - 1] in " \t"):
                return line[:i]
        i += 1
    return line


def _scan_incomplete(s):
    depth = 0
    in_s = False
    in_d = False
    i = 0
    while i < len(s):
        c = s[i]
        if in_d:
            if c == "\\":
                i += 2
                continue
            if c == '"':
                in_d = False
        elif in_s:
            if c == "'":
                in_s = False
        else:
            if c == '"':
                in_d = True
            elif c == "'":
                in_s = True
            elif c in "[{":
                depth += 1
            elif c in "]}":
                depth -= 1
        i += 1
    return depth > 0 or in_s or in_d


_INT_RE = re.compile(r"^[-+]?\d+$")
_FLOAT_RE = re.compile(r"^[-+]?(\d+\.\d*|\.\d+|\d+)([eE][-+]?\d+)?$")


def _resolve_plain(s):
    s = s.strip()
    if s in ("", "~", "null", "Null", "NULL"):
        return None
    if s in ("true", "True", "TRUE"):
        return True
    if s in ("false", "False", "FALSE"):
        return False
    if _INT_RE.match(s):
        return int(s)
    if _FLOAT_RE.match(s):
        return float(s)
    return s


_ESCAPES = {"n": "\n", "t": "\t", "r": "\r", '"': '"', "\\": "\\", "/": "/",
            "0": "\0", " ": " ", "b": "\b", "f": "\f"}


def _parse_dq(s, p):
    assert s[p] == '"'
    p += 1
    out = []
    while p < len(s):
        c = s[p]
        if c == "\\":
            n = s[p + 1]
            if n == "u":
                out.append(chr(int(s[p + 2:p + 6], 16)))
                p += 6
                continue
            if n == "x":
                out.append(chr(int(s[p + 2:p + 4], 16)))
                p += 4
                continue
            out.append(_ESCAPES.get(n, n))
            p += 2
            continue
        if c == '"':
            return "".join(out), p + 1
        out.append(c)
        p += 1
    raise ValueError("unterminated double-quoted string")


def _parse_sq(s, p):
    assert s[p] == "'"
    p += 1
    out = []
    while p < len(s):
        c = s[p]
        if c == "'":
            if p + 1 < len(s) and s[p + 1] == "'":
                out.append("'")
                p += 2
                continue
            return "".join(out), p + 1
        out.append(c)
        p += 1
    raise ValueError("unterminated single-quoted string")


def _skip_ws(s, p):
    while p < len(s) and s[p] in " \t\n":
        p += 1
    return p


def _flow_value(s, p, is_key=False):
    p = _skip_ws(s, p)
    c = s[p]
    if c == "[":
        items = []
        p += 1
        while True:
            p = _skip_ws(s, p)
            if s[p] == "]":
                return items, p + 1
            v, p = _flow_value(s, p)
            items.append(v)
            p = _skip_ws(s, p)
            if s[p] == ",":
                p += 1
            elif s[p] == "]":
                return items, p + 1
            else:
                raise ValueError("bad flow sequence at " + repr(s[p:]))
    if c == "{":
        d = {}
        p += 1
        while True:
            p = _skip_ws(s, p)
            if s[p] == "}":
                return d, p + 1
            k, p = _flow_value(s, p, is_key=True)
            p = _skip_ws(s, p)
            v = None
            if s[p] == ":":
                p = _skip_ws(s, p + 1)
                if s[p] not in ",}":
                    v, p = _flow_value(s, p)
            d[k] = v
            p = _skip_ws(s, p)
            if s[p] == ",":
                p += 1
            elif s[p] == "}":
                return d, p + 1
            else:
                raise ValueError("bad flow mapping at " + repr(s[p:]))
    if c == '"':
        return _parse_dq(s, p)
    if c == "'":
        return _parse_sq(s, p)
    start = p
    while p < len(s):
        ch = s[p]
        if ch in ",]}":
            break
        if ch == ":" and (p + 1 >= len(s) or s[p + 1] in " ,]}"):
            break
        p += 1
    return _resolve_plain(s[start:p]), p


def _parse_inline(s):
    s = s.strip()
    if s and s[0] in "[{\"'":
        v, p = _flow_value(s, 0)
        return v
    return _resolve_plain(s)


def _key_colon(text):
    if not text or text[0] in "[{":
        return -1
    p = 0
    if text[0] in "\"'":
        try:
            _, p = (_parse_dq if text[0] == '"' else _parse_sq)(text, 0)
        except ValueError:
            return -1
        p = _skip_ws(text, p)
        if p < len(text) and text[p] == ":" and (p + 1 == len(text) or text[p + 1] == " "):
            return p
        return -1
    while p < len(text):
        if text[p] == ":" and (p + 1 == len(text) or text[p + 1] == " "):
            return p
        p += 1
    return -1


def _is_seq(text):
    return text == "-" or text.startswith("- ")


class _YamlReader:
    def __init__(self, text):
        self.lines = []
        for raw in text.splitlines():
            if raw.strip() in ("---", "..."):
                continue
            s = _strip_comment(raw).rstrip()
            if not s.strip():
                continue
            self.lines.append((len(s) - len(s.lstrip(" ")), s.strip()))
        self.i = 0

    def parse(self):
        if not self.lines:
            return None
        first = self.lines[0][1]
        if first[0] in "[{":
            return _parse_inline(" ".join(t for _, t in self.lines))
        return self.parse_block(self.lines[0][0])

    def parse_block(self, indent):
        ind, text = self.lines[self.i]
        if _is_seq(text):
            return self.parse_seq(ind)
        if _key_colon(text) < 0:
            self.i += 1
            return self.inline_value(text, ind)
        return self.parse_map(ind)

    def parse_seq(self, ind):
        items = []
        while (self.i < len(self.lines) and self.lines[self.i][0] == ind
               and _is_seq(self.lines[self.i][1])):
            text = self.lines[self.i][1]
            rest = text[1:]
            stripped = rest.lstrip(" ")
            if not stripped:
                self.i += 1
                if self.i < len(self.lines) and self.lines[self.i][0] > ind:
                    items.append(self.parse_block(self.lines[self.i][0]))
                else:
                    items.append(None)
            else:
                sub_ind = ind + 1 + (len(rest) - len(stripped))
                self.lines[self.i] = (sub_ind, stripped)
                items.append(self.parse_block(sub_ind))
        return items

    def parse_map(self, ind):
        d = {}
        while (self.i < len(self.lines) and self.lines[self.i][0] == ind
               and not _is_seq(self.lines[self.i][1])):
            text = self.lines[self.i][1]
            c = _key_colon(text)
            if c < 0:
                raise ValueError("expected mapping key in " + repr(text))
            key = _parse_inline(text[:c].strip())
            val = text[c + 1:].strip()
            self.i += 1
            if val == "":
                if self.i < len(self.lines) and self.lines[self.i][0] > ind:
                    v = self.parse_block(self.lines[self.i][0])
                elif (self.i < len(self.lines) and self.lines[self.i][0] == ind
                      and _is_seq(self.lines[self.i][1])):
                    v = self.parse_seq(ind)
                else:
                    v = None
            elif val[0] in "|>":
                parts = []
                while self.i < len(self.lines) and self.lines[self.i][0] > ind:
                    parts.append(self.lines[self.i][1])
                    self.i += 1
                v = ("\n" if val[0] == "|" else " ").join(parts)
                if "-" not in val:
                    v += "\n"
            else:
                v = self.inline_value(val, ind)
            d[key] = v
        return d

    def inline_value(self, val, ind):
        structured = val[0] in "[{\"'"
        while self.i < len(self.lines) and self.lines[self.i][0] > ind:
            if structured and not _scan_incomplete(val):
                break
            val = val + " " + self.lines[self.i][1]
            self.i += 1
        return _parse_inline(val)


def parse_yaml(text):
    return _YamlReader(text).parse()


# ---------------------------------------------------------------------------
# the test
# ---------------------------------------------------------------------------

def _column(mt, name, type_, *, nullable=True, classification=None,
            accepted_values=None):
    return mt.Column(
        name=name, type=type_, nullable=nullable, default=None, identity=False,
        description="", classification=classification, tags=[],
        accepted_values=accepted_values, meta={}, renamed_from=None,
    )


def _node(mt, name, *, description, tags, columns, primary_key, unique_keys,
          foreign_keys):
    return mt.Node(
        unique_id="entity.shop." + name, resource_type="entity", package="shop",
        name=name, database=None, schema="core", source_name=None,
        description=description, subject_area=None, tags=tags, owner=None,
        meta={}, columns=columns, primary_key=primary_key,
        unique_keys=unique_keys, foreign_keys=foreign_keys, checks=[],
        indexes=[], physical={}, grants=[], renamed_from=None,
        original_file_path="models/" + name + ".yml",
    )


def _build_manifest(mt):
    customer = _node(
        mt, "customer",
        description="Customers",
        tags=["crm"],
        columns=[
            _column(mt, "id", "bigint", nullable=False),
            _column(mt, "email", "string(320)", nullable=False,
                    classification="pii"),
        ],
        primary_key=mt.KeyConstraint(name="pk_customer", columns=["id"],
                                     enforcement="auto"),
        unique_keys=[mt.KeyConstraint(name="uq_customer_email",
                                      columns=["email"], enforcement="auto")],
        foreign_keys=[],
    )
    orders = _node(
        mt, "orders",
        description="",
        tags=[],
        columns=[
            _column(mt, "id", "bigint", nullable=False),
            _column(mt, "customer_id", "bigint", nullable=False),
            _column(mt, "status", "string", accepted_values=["new", "paid"]),
        ],
        primary_key=mt.KeyConstraint(name="pk_orders", columns=["id"],
                                     enforcement="auto"),
        unique_keys=[],
        foreign_keys=[mt.ForeignKey(
            name="fk_orders_customer", columns=["customer_id"],
            ref_unique_id="entity.shop.customer", referenced_columns=["id"],
            on_delete="no_action", on_update="no_action",
            cardinality="many_to_one", optional=False, enforcement="auto",
        )],
    )
    return mt.Manifest(
        metadata=mt.new_metadata(),
        project_name="shop",
        target_name="dev",
        adapter_type="duckdb",
        defaults={"enforcement": "auto", "strict_constraints": False},
        nodes={
            "entity.shop.customer": customer,
            "entity.shop.orders": orders,
        },
    )


def test_ac_dbtx_001_sources_file_shape():
    mt = _load_dep("manifest-types")
    dc = _load_dep("dialect-core")

    manifest = _build_manifest(mt)
    dialect = dc.BaseDialect()

    result = dbt_exporter.export(manifest, dialect)

    assert "sources/core.yml" in result, sorted(result)
    text = result["sources/core.yml"]
    assert isinstance(text, str)

    doc = parse_yaml(text)
    sources = field(doc, "sources")
    matching = [s for s in sources if field(s, "name") == "core"]
    assert len(matching) == 1, sources
    source = matching[0]

    tables = field(source, "tables")
    customers = [t for t in tables if field(t, "name") == "customer"]
    assert len(customers) == 1, tables
    customer = customers[0]

    assert field(customer, "description") == "Customers"
    assert field(customer, "tags") == ["crm"]
    assert field(field(field(customer, "meta"), "dmt"), "unique_id") == "entity.shop.customer"

    columns = {field(c, "name"): c for c in field(customer, "columns")}
    assert "id" in columns and "email" in columns, columns

    id_col = columns["id"]
    assert field(id_col, "data_type") == "BIGINT"
    assert field(id_col, "data_tests") == ["not_null", "unique"]

    email_col = columns["email"]
    assert field(field(field(email_col, "meta"), "dmt"), "classification") == "pii"